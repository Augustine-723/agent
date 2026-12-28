"""Secure bidirectional Discord Companion adapter wired to canonical runtime19/dispatch17/execution_policy.

Design invariants:
- Fail-closed owner identity allowlist AND private channel allowlist (DMs disabled unless allow_dm=True).
- Zero arbitrary shell execution: natural-language submissions go through execution_policy.route_instruction()
  and runtime19.submit() with exact contract compliance and deterministic authorization enforcement.
- Restart-safe, atomic, single-use, expiring, HMAC-SHA256 approval tokens bound to
  (action, task_id, candidate_sha, scope, expires_at, nonce) via optional SQLiteApprovalStore.
- Anti-spam notification deduplication, rate limiting, secret redaction, and mention neutralization.
- Safe deliverable filtering reusing runtime19._safe_deliverable_name().
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time

import execution_policy
import runtime19

# Strict command grammar (never passes raw shell commands to subprocess)
_CMD_STATUS = re.compile(r"^/status(?:\s+([a-zA-Z0-9._-]+))?(?:\s+([a-fA-F0-9]{8,64}))?$")
_CMD_CONTROL = re.compile(r"^/(pause|resume|cancel)\s+([a-zA-Z0-9._-]+)\s+([a-fA-F0-9]{8,64})$")
_CMD_APPROVE = re.compile(r"^/approve\s+([A-Za-z0-9._:-]+)$")
_CMD_AUTODEV = re.compile(r"^/autodev\s+(pause|resume|status)$")
_CMD_TASK = re.compile(r"^/task\s+([a-zA-Z0-9._-]+)\s+(.+)$", re.S)
_SENSITIVE_ACTIONS = frozenset({"deploy_production", "privilege_expansion", "destructive_op", "new_spending"})
_SECRET_REDACT = re.compile(
    r"(?i)(?:sk-[a-z0-9]{12,}|ghp_[a-z0-9]{20,}|(?:token|secret|password|api[_-]?key)\s*[:=]\s*[^\s,;]+)"
)
_REQUIRED_APR_KEYS = frozenset({"expected_action", "expected_task_id", "expected_sha", "expected_scope"})
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_FRIENDLY_STATE_ZH = {
    "QUEUED": "排隊中",
    "RUNNING": "執行中",
    "WAITING": "等待中",
    "COMPLETED": "已完成",
    "FAILED": "未完成",
    "CANCELLED": "已取消",
    "CANCELED": "已取消",
    "BLOCKED": "需要協助",
    "TIMED_OUT": "已逾時",
}
_FRIENDLY_STATE_EN = {
    "QUEUED": "Queued",
    "RUNNING": "Working",
    "WAITING": "Waiting",
    "COMPLETED": "Done",
    "FAILED": "Couldn't finish",
    "CANCELLED": "Canceled",
    "CANCELED": "Canceled",
    "BLOCKED": "Needs attention",
    "TIMED_OUT": "Timed out",
}


def _is_zh(text):
    return bool(_CJK_RE.search(str(text or "")))


def friendly_state(state, zh=False):
    key = str(state or "UNKNOWN").upper()
    table = _FRIENDLY_STATE_ZH if zh else _FRIENDLY_STATE_EN
    return table.get(key, key.title())


def prepare_report_summary_and_attachment(finding_text, *, inline_limit=950, preview_limit=720):
    """Return (summary_text, full_report_bytes_or_None) so long reports are never silently truncated."""
    safe = _SECRET_REDACT.sub("[REDACTED]", str(finding_text or "")).strip()
    if len(safe) <= inline_limit:
        return safe, None
    # Break cleanly at a paragraph, newline, or sentence boundary
    head = safe[:preview_limit]
    for sep in ("\n\n", "\n", "。", ". "):
        idx = head.rfind(sep)
        if idx >= preview_limit // 2:
            head = head[:idx + (1 if sep in ("。", ".") else 0)].strip()
            break
    zh = _is_zh(safe)
    suffix = "\n\n（完整內容已整理為下方可下載報告。）" if zh else "\n\n(Full report attached below.)"
    return head + suffix, safe.encode("utf-8")


class SQLiteApprovalStore:
    """Restart-safe, cross-process atomic single-use approval token store backed by SQLite."""

    def __init__(self, db_path):
        self.db_path = str(db_path)
        with self._connect() as con:
            con.execute(
                """CREATE TABLE IF NOT EXISTS discord_approvals (
                    token_id TEXT PRIMARY KEY,
                    nonce TEXT UNIQUE NOT NULL,
                    payload_json TEXT NOT NULL,
                    mac TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    consumed INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    consumed_at INTEGER
                )"""
            )

    def _connect(self):
        con = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)
        con.row_factory = sqlite3.Row
        return con

    def put(self, token_id, payload, mac, created_at):
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                """INSERT INTO discord_approvals (token_id, nonce, payload_json, mac, expires_at, consumed, created_at)
                   VALUES (?, ?, ?, ?, ?, 0, ?)""",
                (token_id, payload["nonce"], body, mac, int(payload["expires_at"]), int(created_at)),
            )
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def get(self, token_id):
        con = self._connect()
        try:
            row = con.execute(
                "SELECT token_id, nonce, payload_json, mac, expires_at, consumed FROM discord_approvals WHERE token_id=?",
                (token_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "payload": json.loads(row["payload_json"]),
                "mac": row["mac"],
                "consumed": bool(row["consumed"]),
            }
        finally:
            con.close()

    def consume_atomic(self, token_id, now_ts):
        """Atomically mark token consumed if unconsumed. Returns True iff this caller won the race."""
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                "UPDATE discord_approvals SET consumed=1, consumed_at=? WHERE token_id=? AND consumed=0",
                (int(now_ts), token_id),
            )
            won = cur.rowcount == 1
            con.execute("COMMIT")
            return won
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()


class SQLiteMessageDedup:
    """Restart-safe idempotency table preventing duplicate inbound Discord command handling."""

    def __init__(self, db_path):
        self.db_path = str(db_path)
        con = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            con.execute(
                """CREATE TABLE IF NOT EXISTS discord_seen_messages (
                    message_id TEXT PRIMARY KEY,
                    seen_at INTEGER NOT NULL
                )"""
            )
            con.commit()
        finally:
            con.close()

    def claim(self, message_id, now_ts=None):
        """Return True iff this message_id has never been processed before."""
        mid = str(message_id or "").strip()
        if not mid:
            return False
        ts = int(time.time() if now_ts is None else now_ts)
        con = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            cur = con.execute(
                "INSERT OR IGNORE INTO discord_seen_messages (message_id, seen_at) VALUES (?, ?)",
                (mid, ts),
            )
            con.commit()
            return cur.rowcount == 1
        finally:
            con.close()


# Durable delivery outbox states (channel-agnostic)
DELIVERY_PENDING = "PENDING"
DELIVERY_IN_FLIGHT = "IN_FLIGHT"
DELIVERY_DELIVERED = "DELIVERED"
DELIVERY_PENDING_VERIFY = "PENDING_VERIFY"
DELIVERY_BLOCKED_ARTIFACT = "BLOCKED_ARTIFACT"
DELIVERY_BLOCKED_LOOKUP = "BLOCKED_LOOKUP"

_WATCHED_MIGRATION_COLUMNS = (
    ("delivery_state", "TEXT NOT NULL DEFAULT 'PENDING'"),
    ("message_id", "TEXT"),
    ("idempotency_key", "TEXT"),
    ("attempt_count", "INTEGER NOT NULL DEFAULT 0"),
    ("lease_owner", "TEXT"),
    ("lease_token", "TEXT"),
    ("lease_expires_at", "INTEGER"),
    ("last_error", "TEXT"),
    ("payload_hash", "TEXT"),
    ("artifact_manifest", "TEXT"),
    ("send_attempt_at", "REAL"),
    ("send_started_at", "REAL"),
)


class SQLiteWatchedTasks:
    """Restart-safe durable outbox of watched tasks awaiting terminal result/artifact delivery.

    Delivery states:
      - PENDING: Ready to attempt delivery.
      - IN_FLIGHT: Claimed by a worker with a bounded lease before calling the sender.
      - PENDING_VERIFY: Outcome is uncertain (e.g. post-accept timeout, expired IN_FLIGHT lease,
        or legacy delivered=1 row without a message_id receipt). Must be reconciled, never blindly resent.
      - BLOCKED_ARTIFACT: Required artifact is missing, unsafe, or failed integrity verification.
      - DELIVERED: Finalized after confirmed delivery or verified reconciliation receipt.
    """

    def __init__(self, db_path):
        self.db_path = str(db_path)
        con = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            con.execute(
                """CREATE TABLE IF NOT EXISTS discord_watched_tasks (
                    task_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    reply_message_id TEXT,
                    last_state TEXT NOT NULL DEFAULT 'QUEUED',
                    delivered INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    delivery_state TEXT NOT NULL DEFAULT 'PENDING',
                    message_id TEXT,
                    idempotency_key TEXT,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    lease_owner TEXT,
                    lease_token TEXT,
                    lease_expires_at INTEGER,
                    last_error TEXT,
                    payload_hash TEXT,
                    artifact_manifest TEXT,
                    send_attempt_at REAL,
                    send_started_at REAL
                )"""
            )
            cols = {row[1] for row in con.execute("PRAGMA table_info(discord_watched_tasks)").fetchall()}
            had_receipt_schema = "message_id" in cols and "delivery_state" in cols and "lease_token" in cols
            for col_name, col_ddl in _WATCHED_MIGRATION_COLUMNS:
                if col_name not in cols:
                    con.execute(f"ALTER TABLE discord_watched_tasks ADD COLUMN {col_name} {col_ddl}")
            if not had_receipt_schema:
                now = int(time.time())
                # Legacy rows marked delivered=1 cannot be promoted without verified receipt reconciliation.
                con.execute(
                    """UPDATE discord_watched_tasks
                       SET delivery_state=?, last_error=COALESCE(last_error, 'legacy_unverified_delivery'), updated_at=?
                       WHERE delivered=1 AND delivery_state!=?""",
                    (DELIVERY_PENDING_VERIFY, now, DELIVERY_DELIVERED),
                )
                con.execute(
                    """UPDATE discord_watched_tasks
                       SET delivery_state=?
                       WHERE delivered=0 AND (delivery_state IS NULL OR delivery_state='')""",
                    (DELIVERY_PENDING,),
                )
            con.execute(
                """CREATE TABLE IF NOT EXISTS discord_message_task_map (
                    message_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )"""
            )
            con.execute(
                """CREATE TABLE IF NOT EXISTS discord_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )"""
            )
            con.commit()
        finally:
            con.close()

    def record_message_task(self, message_id, task_id, project_id, now_ts=None):
        """Durably map a Discord message ID (bot ack/delivery or user msg) to (task_id, project_id)."""
        if not message_id or not task_id:
            return
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level="")
        try:
            con.execute(
                """INSERT OR REPLACE INTO discord_message_task_map
                   (message_id, task_id, project_id, created_at)
                   VALUES (?, ?, ?, ?)""",
                (str(message_id), str(task_id), str(project_id or "system-inspection"), ts),
            )
            con.commit()
        finally:
            con.close()

    def resolve_task_by_message(self, message_id):
        """Resolve (task_id, project_id) from a replied-to Discord message ID."""
        if not message_id:
            return None
        con = self._connect(isolation_level="")
        try:
            row = con.execute(
                "SELECT task_id, project_id FROM discord_message_task_map WHERE message_id=?",
                (str(message_id),),
            ).fetchone()
            if row:
                return {"task_id": row["task_id"], "project_id": row["project_id"]}
            row2 = con.execute(
                "SELECT task_id, project_id FROM discord_watched_tasks WHERE message_id=? OR reply_message_id=?",
                (str(message_id), str(message_id)),
            ).fetchone()
            return {"task_id": row2["task_id"], "project_id": row2["project_id"]} if row2 else None
        finally:
            con.close()

    def get_recent_tasks(self, channel_id, *, limit=3):
        """Return most recent watched tasks for a channel (for safe contextual disambiguation)."""
        con = self._connect(isolation_level="")
        try:
            rows = con.execute(
                """SELECT task_id, project_id, last_state, delivery_state, updated_at
                   FROM discord_watched_tasks
                   WHERE channel_id=?
                   ORDER BY updated_at DESC, created_at DESC
                   LIMIT ?""",
                (str(channel_id), int(limit)),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            con.close()

    def get_meta(self, key, default=None):
        con = self._connect(isolation_level="")
        try:
            row = con.execute("SELECT value FROM discord_meta WHERE key=?", (str(key),)).fetchone()
            return row["value"] if row else default
        finally:
            con.close()

    def set_meta(self, key, value):
        con = self._connect(isolation_level="")
        try:
            con.execute(
                "INSERT OR REPLACE INTO discord_meta (key, value) VALUES (?, ?)",
                (str(key), str(value)),
            )
            con.commit()
        finally:
            con.close()

    def _connect(self, isolation_level=None):
        con = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=isolation_level)
        con.row_factory = sqlite3.Row
        return con

    def watch(self, task_id, project_id, channel_id, reply_message_id=None, now_ts=None):
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level="")
        try:
            con.execute(
                """INSERT OR IGNORE INTO discord_watched_tasks
                   (task_id, project_id, channel_id, reply_message_id, last_state, delivered,
                    created_at, updated_at, delivery_state)
                   VALUES (?, ?, ?, ?, 'QUEUED', 0, ?, ?, ?)""",
                (str(task_id), str(project_id), str(channel_id), str(reply_message_id or ""), ts, ts, DELIVERY_PENDING),
            )
            con.commit()
        finally:
            con.close()

    def get_task(self, task_id):
        con = self._connect(isolation_level="")
        try:
            row = con.execute(
                """SELECT task_id, project_id, channel_id, reply_message_id, last_state,
                          delivered, created_at, updated_at, delivery_state, message_id,
                          idempotency_key, attempt_count, lease_owner, lease_token, lease_expires_at,
                          last_error, payload_hash, artifact_manifest, send_attempt_at, send_started_at
                   FROM discord_watched_tasks
                   WHERE task_id=?""",
                (str(task_id),),
            ).fetchone()
            return dict(row) if row else None
        finally:
            con.close()

    def list_pending(self):
        con = self._connect(isolation_level="")
        try:
            rows = con.execute(
                """SELECT task_id, project_id, channel_id, reply_message_id, last_state,
                          delivered, created_at, updated_at, delivery_state, message_id, idempotency_key,
                          attempt_count, lease_owner, lease_token, lease_expires_at, last_error,
                          payload_hash, artifact_manifest, send_attempt_at, send_started_at
                   FROM discord_watched_tasks
                   WHERE delivered=0 OR delivery_state IN (?, ?, ?, ?, ?)
                   ORDER BY created_at ASC""",
                (
                    DELIVERY_PENDING,
                    DELIVERY_IN_FLIGHT,
                    DELIVERY_PENDING_VERIFY,
                    DELIVERY_BLOCKED_ARTIFACT,
                    DELIVERY_BLOCKED_LOOKUP,
                ),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            con.close()

    def list_unverified(self):
        """Return tasks awaiting reconciliation (PENDING_VERIFY or legacy delivered=1 without message_id)."""
        con = self._connect(isolation_level="")
        try:
            rows = con.execute(
                """SELECT task_id, project_id, channel_id, reply_message_id, last_state,
                          delivered, delivery_state, message_id, idempotency_key,
                          attempt_count, last_error, payload_hash, artifact_manifest, send_attempt_at, send_started_at
                   FROM discord_watched_tasks
                   WHERE delivery_state=?
                   ORDER BY created_at ASC""",
                (DELIVERY_PENDING_VERIFY,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            con.close()

    def reconcile_legacy_unverified(self, now_ts=None):
        """Flag any delivered=1 rows lacking a message_id receipt as PENDING_VERIFY. Returns affected count."""
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                """UPDATE discord_watched_tasks
                   SET delivery_state=?, last_error=COALESCE(last_error, 'legacy_missing_message_id'), updated_at=?
                   WHERE delivered=1 AND (message_id IS NULL OR message_id='') AND delivery_state!=?""",
                (DELIVERY_PENDING_VERIFY, ts, DELIVERY_PENDING_VERIFY),
            )
            count = cur.rowcount
            con.execute("COMMIT")
            return count
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def expire_stale_leases(self, now_ts=None):
        """Move expired IN_FLIGHT leases to PENDING_VERIFY (never blind-retry unknown outcomes)."""
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                """UPDATE discord_watched_tasks
                   SET delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                       last_error='in_flight_lease_expired', updated_at=?
                   WHERE delivery_state=? AND lease_expires_at IS NOT NULL AND lease_expires_at<=?""",
                (DELIVERY_PENDING_VERIFY, ts, DELIVERY_IN_FLIGHT, ts),
            )
            count = cur.rowcount
            con.execute("COMMIT")
            return count
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def record_send_attempt(self, task_id, now_ts=None):
        """Persist the exact floating-point Unix timestamp of a send attempt."""
        attempt_ts = float(time.time() if now_ts is None else now_ts)
        updated_ts = int(attempt_ts)
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                """UPDATE discord_watched_tasks
                   SET send_attempt_at=?, updated_at=?
                   WHERE task_id=?""",
                (attempt_ts, updated_ts, str(task_id)),
            )
            ok = cur.rowcount == 1
            con.execute("COMMIT")
            return ok
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def claim_for_delivery(
        self,
        task_id,
        owner="delivery-worker",
        lease_s=60,
        idempotency_key=None,
        payload_hash=None,
        artifact_manifest=None,
        now_ts=None,
        lease_token=None,
    ):
        """Atomically lease a task for sending with a fencing token.

        Returns True iff this caller owns the IN_FLIGHT transition.
        """
        attempt_ts = float(time.time() if now_ts is None else now_ts)
        ts = int(attempt_ts)
        expires = ts + max(1, int(lease_s))
        tok = str(lease_token).strip() if lease_token is not None and str(lease_token).strip() else secrets.token_hex(12)
        manifest_json = json.dumps(artifact_manifest, sort_keys=True) if artifact_manifest is not None else None
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                """UPDATE discord_watched_tasks
                   SET delivery_state=?, lease_owner=?, lease_token=?, lease_expires_at=?,
                       idempotency_key=COALESCE(?, idempotency_key),
                       payload_hash=COALESCE(?, payload_hash),
                       artifact_manifest=COALESCE(?, artifact_manifest),
                       attempt_count=attempt_count+1,
                       send_attempt_at=?,
                       send_started_at=COALESCE(send_started_at, ?),
                       last_error=NULL,
                       updated_at=?
                   WHERE task_id=? AND delivered=0 AND delivery_state IN (?, ?, ?)""",
                (
                    DELIVERY_IN_FLIGHT,
                    str(owner),
                    tok,
                    expires,
                    idempotency_key,
                    payload_hash,
                    manifest_json,
                    attempt_ts,
                    attempt_ts,
                    ts,
                    str(task_id),
                    DELIVERY_PENDING,
                    DELIVERY_BLOCKED_ARTIFACT,
                    DELIVERY_BLOCKED_LOOKUP,
                ),
            )
            won = cur.rowcount == 1
            con.execute("COMMIT")
            return won
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def mark_pending_verify(
        self,
        task_id,
        reason="unknown_ack",
        now_ts=None,
        idempotency_key=None,
        payload_hash=None,
        lease_token=None,
    ):
        """Move task to PENDING_VERIFY when delivery outcome is uncertain (no blind resend).

        When lease_token is provided, requires the matching unexpired IN_FLIGHT lease.
        """
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            if lease_token is not None:
                cur = con.execute(
                    """UPDATE discord_watched_tasks
                       SET delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                           last_error=?,
                           idempotency_key=COALESCE(?, idempotency_key),
                           payload_hash=COALESCE(?, payload_hash),
                           updated_at=?
                       WHERE task_id=? AND delivery_state=? AND lease_token=?
                         AND (lease_expires_at IS NULL OR lease_expires_at>?)""",
                    (
                        DELIVERY_PENDING_VERIFY,
                        str(reason)[:240],
                        idempotency_key,
                        payload_hash,
                        ts,
                        str(task_id),
                        DELIVERY_IN_FLIGHT,
                        str(lease_token),
                        ts,
                    ),
                )
            else:
                cur = con.execute(
                    """UPDATE discord_watched_tasks
                       SET delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                           last_error=?,
                           idempotency_key=COALESCE(?, idempotency_key),
                           payload_hash=COALESCE(?, payload_hash),
                           updated_at=?
                       WHERE task_id=? AND delivery_state NOT IN (?, ?)""",
                    (
                        DELIVERY_PENDING_VERIFY,
                        str(reason)[:240],
                        idempotency_key,
                        payload_hash,
                        ts,
                        str(task_id),
                        DELIVERY_DELIVERED,
                        DELIVERY_IN_FLIGHT,
                    ),
                )
            ok = cur.rowcount == 1
            con.execute("COMMIT")
            return ok
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def mark_pending_retry(
        self,
        task_id,
        reason="send_failed",
        now_ts=None,
        lease_token=None,
        expected_state=None,
        expected_idempotency_key=None,
        expected_attempt_count=None,
        expected_send_attempt_at=None,
    ):
        """Return task to PENDING after a definitive non-delivery failure or confirmed-absent reconciliation.

        When lease_token is provided, requires the matching unexpired IN_FLIGHT lease.
        When expected_* fields are provided, binds atomically to that exact attempt/generation
        so stale strong-absence proofs can never reset a newer attempt (ABA prevention).
        """
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            if lease_token is not None:
                cur = con.execute(
                    """UPDATE discord_watched_tasks
                       SET delivered=0, delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                           last_error=?, updated_at=?
                       WHERE task_id=? AND delivery_state=? AND lease_token=?
                         AND (lease_expires_at IS NULL OR lease_expires_at>?)""",
                    (
                        DELIVERY_PENDING,
                        str(reason)[:240],
                        ts,
                        str(task_id),
                        DELIVERY_IN_FLIGHT,
                        str(lease_token),
                        ts,
                    ),
                )
            elif any(v is not None for v in (expected_state, expected_idempotency_key, expected_attempt_count, expected_send_attempt_at)):
                clauses = ["task_id=?", "delivery_state NOT IN (?, ?)"]
                params = [DELIVERY_PENDING, str(reason)[:240], ts, str(task_id), DELIVERY_DELIVERED, DELIVERY_IN_FLIGHT]
                if expected_state is not None:
                    clauses.append("delivery_state=?")
                    params.append(str(expected_state))
                if expected_idempotency_key is not None:
                    clauses.append("idempotency_key=?")
                    params.append(str(expected_idempotency_key))
                if expected_attempt_count is not None:
                    clauses.append("attempt_count=?")
                    params.append(int(expected_attempt_count))
                if expected_send_attempt_at is not None:
                    clauses.append("send_attempt_at=?")
                    params.append(float(expected_send_attempt_at))
                cur = con.execute(
                    f"""UPDATE discord_watched_tasks
                        SET delivered=0, delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                            last_error=?, updated_at=?
                        WHERE {' AND '.join(clauses)}""",
                    tuple(params),
                )
            else:
                cur = con.execute(
                    """UPDATE discord_watched_tasks
                       SET delivered=0, delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                           last_error=?, updated_at=?
                       WHERE task_id=? AND delivery_state NOT IN (?, ?)""",
                    (
                        DELIVERY_PENDING,
                        str(reason)[:240],
                        ts,
                        str(task_id),
                        DELIVERY_DELIVERED,
                        DELIVERY_IN_FLIGHT,
                    ),
                )
            ok = cur.rowcount == 1
            con.execute("COMMIT")
            return ok
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def mark_blocked_artifact(self, task_id, reason="missing_artifact", now_ts=None, artifact_manifest=None):
        """Mark task BLOCKED_ARTIFACT so incomplete deliveries are never marked delivered.

        Uses an explicit pre-send allow-list so stale watchers can NEVER overwrite
        PENDING_VERIFY, IN_FLIGHT, or DELIVERED.
        """
        ts = int(time.time() if now_ts is None else now_ts)
        manifest_json = json.dumps(artifact_manifest, sort_keys=True) if artifact_manifest is not None else None
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                """UPDATE discord_watched_tasks
                   SET delivered=0, delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                       last_error=?, artifact_manifest=COALESCE(?, artifact_manifest), updated_at=?
                   WHERE task_id=? AND delivery_state IN (?, ?, ?)""",
                (
                    DELIVERY_BLOCKED_ARTIFACT,
                    str(reason)[:240],
                    manifest_json,
                    ts,
                    str(task_id),
                    DELIVERY_PENDING,
                    DELIVERY_BLOCKED_ARTIFACT,
                    DELIVERY_BLOCKED_LOOKUP,
                ),
            )
            ok = cur.rowcount == 1
            con.execute("COMMIT")
            return ok
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def mark_blocked_lookup(self, task_id, reason="task_lookup_unavailable", now_ts=None):
        """Mark task BLOCKED_LOOKUP when it cannot be located via workspace() or direct lookup.

        Uses an explicit pre-send allow-list so stale watchers can NEVER overwrite
        PENDING_VERIFY, IN_FLIGHT, or DELIVERED.
        """
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                """UPDATE discord_watched_tasks
                   SET delivered=0, delivery_state=?, lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                       last_error=?, updated_at=?
                   WHERE task_id=? AND delivery_state IN (?, ?, ?)""",
                (
                    DELIVERY_BLOCKED_LOOKUP,
                    str(reason)[:240],
                    ts,
                    str(task_id),
                    DELIVERY_PENDING,
                    DELIVERY_BLOCKED_ARTIFACT,
                    DELIVERY_BLOCKED_LOOKUP,
                ),
            )
            ok = cur.rowcount == 1
            con.execute("COMMIT")
            return ok
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def update_state(self, task_id, state, now_ts=None):
        ts = int(time.time() if now_ts is None else now_ts)
        con = self._connect(isolation_level="")
        try:
            con.execute(
                "UPDATE discord_watched_tasks SET last_state=?, updated_at=? WHERE task_id=?",
                (str(state), ts, str(task_id)),
            )
            con.commit()
        finally:
            con.close()

    def mark_delivered(self, task_id, final_state, now_ts=None, message_id=None, lease_token=None, verified_receipt=False):
        """Finalize a task as DELIVERED only with a receipt message_id (or explicit verified_receipt=True).

        When lease_token is provided, requires the matching unexpired IN_FLIGHT lease.
        """
        ts = int(time.time() if now_ts is None else now_ts)
        mid = str(message_id).strip() if message_id is not None and str(message_id).strip() else None
        if not mid and not verified_receipt:
            return False
        con = self._connect(isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            if lease_token is not None:
                cur = con.execute(
                    """UPDATE discord_watched_tasks
                       SET last_state=?, delivered=1, delivery_state=?,
                           message_id=COALESCE(?, message_id),
                           lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL, last_error=NULL, updated_at=?
                       WHERE task_id=? AND delivery_state=? AND lease_token=?
                         AND (lease_expires_at IS NULL OR lease_expires_at>?)""",
                    (
                        str(final_state),
                        DELIVERY_DELIVERED,
                        mid,
                        ts,
                        str(task_id),
                        DELIVERY_IN_FLIGHT,
                        str(lease_token),
                        ts,
                    ),
                )
            else:
                cur = con.execute(
                    """UPDATE discord_watched_tasks
                       SET last_state=?, delivered=1, delivery_state=?,
                           message_id=COALESCE(?, message_id),
                           lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL, last_error=NULL, updated_at=?
                       WHERE task_id=? AND delivery_state NOT IN (?, ?)""",
                    (
                        str(final_state),
                        DELIVERY_DELIVERED,
                        mid,
                        ts,
                        str(task_id),
                        DELIVERY_DELIVERED,
                        DELIVERY_IN_FLIGHT,
                    ),
                )
            won = cur.rowcount == 1
            con.execute("COMMIT")
            return won
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()


@dataclass(frozen=True)
class DiscordAuthConfig:
    owner_user_ids: frozenset
    allowed_channel_ids: frozenset
    approval_secret: str
    default_project_id: str = "system-inspection"
    min_notify_interval_s: float = 30.0
    allow_dm: bool = False
    max_approval_ttl_s: int = 3600


class DiscordCompanion:
    """Thread-safe & restart-safe secure command router and approval verifier for DuoAI."""

    def __init__(self, config: DiscordAuthConfig, *, runtime_mod=None, clock=None, approval_store=None, classifier=None, watched_tasks=None):
        self.config = config
        self.rt = runtime_mod if runtime_mod is not None else runtime19
        self._clock = clock if clock is not None else time.time
        self._lock = threading.Lock()
        self._store = approval_store
        self._classifier = classifier
        self._watched = watched_tasks
        self._used_nonces = set()
        self._issued_approvals = {}
        self._last_notify = {}  # key -> (timestamp, payload_hash)

    def authorize_event(self, *, user_id, channel_id, is_dm=False):
        """Fail-closed sender + channel authorization."""
        uid = str(user_id or "").strip()
        cid = str(channel_id or "").strip()
        if not self.config.owner_user_ids:
            return False, "owner_allowlist_not_configured"
        if uid not in self.config.owner_user_ids:
            return False, "unauthorized_user"
        if is_dm:
            if not self.config.allow_dm:
                return False, "dm_not_authorized"
            if not cid:
                return False, "missing_dm_channel_id"
            return True, "ok"
        if not self.config.allowed_channel_ids or cid not in self.config.allowed_channel_ids:
            return False, "unauthorized_channel"
        return True, "ok"

    def issue_approval_token(self, *, action, task_id, candidate_sha, scope, ttl_s=600):
        """Create a scoped, expiring, single-use HMAC-SHA256 approval token bound to exact target."""
        if not self.config.approval_secret or len(self.config.approval_secret) < 16:
            raise ValueError("approval_secret must be at least 16 characters")
        if action not in _SENSITIVE_ACTIONS:
            raise ValueError(f"unsupported approval action: {action}")
        ttl = int(ttl_s)
        if ttl <= 0 or ttl > self.config.max_approval_ttl_s:
            raise ValueError(f"ttl_s must be in [1, {self.config.max_approval_ttl_s}]")
        now = int(self._clock())
        nonce = secrets.token_hex(8)
        payload = {
            "action": str(action),
            "task_id": str(task_id),
            "candidate_sha": str(candidate_sha),
            "scope": str(scope),
            "expires_at": now + ttl,
            "nonce": nonce,
        }
        token_id = f"apr-{nonce}"
        mac = self._sign(payload)
        if self._store is not None:
            self._store.put(token_id, payload, mac, created_at=now)
        else:
            with self._lock:
                self._issued_approvals[token_id] = {"payload": payload, "mac": mac, "consumed": False}
        return token_id, dict(payload)

    def _sign(self, payload):
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hmac.new(self.config.approval_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    def verify_and_consume_approval(self, token_id, *, expected_action, expected_task_id, expected_sha, expected_scope):
        """Atomic single-use verification bound to exact action, task_id, candidate_sha, scope, and expiration."""
        now = int(self._clock())
        if self._store is not None:
            rec = self._store.get(token_id)
            if not rec:
                return False, "unknown_approval_token"
            payload = rec["payload"]
            if not hmac.compare_digest(rec["mac"], self._sign(payload)):
                return False, "invalid_signature"
            if rec["consumed"]:
                return False, "approval_already_consumed"
            if now >= int(payload["expires_at"]):
                return False, "approval_expired"
            for field, exp in (
                ("action", expected_action),
                ("task_id", expected_task_id),
                ("candidate_sha", expected_sha),
                ("scope", expected_scope),
            ):
                if payload[field] != exp:
                    return False, f"{field}_mismatch"
            if not self._store.consume_atomic(token_id, now):
                return False, "approval_already_consumed"
            return True, "approved"

        with self._lock:
            rec = self._issued_approvals.get(token_id)
            if not rec:
                return False, "unknown_approval_token"
            payload = rec["payload"]
            if not hmac.compare_digest(rec["mac"], self._sign(payload)):
                return False, "invalid_signature"
            if payload["nonce"] in self._used_nonces:
                return False, "approval_already_consumed"
            if now >= int(payload["expires_at"]):
                return False, "approval_expired"
            for field, exp in (
                ("action", expected_action),
                ("task_id", expected_task_id),
                ("candidate_sha", expected_sha),
                ("scope", expected_scope),
            ):
                if payload[field] != exp:
                    return False, f"{field}_mismatch"
            self._used_nonces.add(payload["nonce"])
            return True, "approved"

    def _autodev_control(self, op, *, state_dir=None):
        """Control/read autonomous dev loop state using the exact autodev_ctl.lock contract.

        Uses `autodev_ctl.lock` (matching autonomous_dev_loop._ctl_lock_path) instead of
        `autodev.lock` so pause/resume/status stay responsive even during long-running ticks.
        """
        import fcntl as _fcntl
        import json as _json
        import os as _os
        from pathlib import Path as _Path
        base = _Path(state_dir) if state_dir is not None else (_Path.home() / ".duo-research")
        ctl_lock_path = base / "autodev_ctl.lock"
        state_path = base / "autodev_state.json"
        backlog_path = base / "autodev_backlog.json"

        def _load_json(p, default):
            try:
                data = _json.loads(p.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else dict(default)
            except Exception:
                return dict(default)

        def _atomic_write(p, data):
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f"{p.name}.{_os.getpid()}.{time.time_ns()}.tmp")
            tmp.write_text(_json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            _os.replace(tmp, p)

        base.mkdir(parents=True, exist_ok=True)
        lock_mode = _fcntl.LOCK_SH if op == "status" else _fcntl.LOCK_EX
        with open(ctl_lock_path, "a+") as lf:
            _fcntl.flock(lf.fileno(), lock_mode)
            try:
                st = _load_json(state_path, {"paused": False, "sessions": []})
                bl = _load_json(backlog_path, {"objectives": []})
                if op == "pause":
                    st["paused"] = True
                    _atomic_write(state_path, st)
                    return {"ok": True, "action": "autodev_pause", "reply": "已暫停自動開發排程（不會再啟動新回合）。"}
                if op == "resume":
                    st["paused"] = False
                    _atomic_write(state_path, st)
                    return {"ok": True, "action": "autodev_resume", "reply": "已恢復自動開發排程。"}
                objs = bl.get("objectives", []) if isinstance(bl.get("objectives"), list) else []
                pend = sum(1 for o in objs if isinstance(o, dict) and o.get("status") == "pending")
                comp_n = sum(1 for o in objs if isinstance(o, dict) and o.get("status") == "completed")
                ledger = _load_json(base / "autodev_quota_ledger.json", {})
                last_dec = ledger.get("last_decision") if isinstance(ledger.get("last_decision"), dict) else {}
                timer_state = "unknown"
                if state_dir is None:
                    try:
                        import subprocess as _sp
                        tp = _sp.run(
                            ["systemctl", "--user", "is-active", "duo-autodev-tick.timer"],
                            capture_output=True, text=True, timeout=2,
                        )
                        timer_state = (tp.stdout or "").strip() or "unknown"
                    except Exception:
                        timer_state = "unknown"
                mode = "已暫停" if st.get("paused") else ("待命中" if pend == 0 else "運行中")
                parts = [f"自動開發狀態：{mode}（已完成 {comp_n} 項、待處理 {pend} 項）"]
                if timer_state != "unknown":
                    parts.append(f"排程 timer：{timer_state}")
                if last_dec:
                    idle_r = last_dec.get("idle_reason") or "ok"
                    interval_s = last_dec.get("recommended_interval_s")
                    next_at = last_dec.get("next_tick_at")
                    if isinstance(next_at, (int, float)):
                        rem_s = max(0, int(float(next_at) - time.time()))
                        parts.append(f"最近決策：{idle_r}（間隔 {interval_s}s，下次檢查約 {rem_s}s 後）")
                    else:
                        parts.append(f"最近決策：{idle_r}")
                provs = ledger.get("providers") if isinstance(ledger.get("providers"), dict) else {}
                obs_times = []
                q_bits = []
                for pn in sorted(provs.keys()):
                    wins = (provs[pn] or {}).get("windows") if isinstance(provs[pn], dict) else {}
                    if not isinstance(wins, dict):
                        continue
                    sw = wins.get("short") or {}
                    ww = wins.get("weekly") or {}
                    for wobj in (sw, ww):
                        if isinstance(wobj, dict) and isinstance(wobj.get("at"), (int, float)):
                            obs_times.append(float(wobj["at"]))
                    if sw.get("left_pct") is not None or ww.get("left_pct") is not None:
                        q_bits.append(f"{pn} 5h:{sw.get('left_pct', '?')}% / 週:{ww.get('left_pct', '?')}%")
                if q_bits:
                    now_s = time.time()
                    oldest_obs = min(obs_times) if obs_times else (ledger.get("updated_at") if isinstance(ledger.get("updated_at"), (int, float)) else None)
                    if oldest_obs is None:
                        q_label = "配額（觀測時間未知）"
                    else:
                        age_s = max(0.0, now_s - float(oldest_obs))
                        q_label = f"配額（已過期 {int(age_s // 60)} 分鐘，非即時）" if age_s > 1800.0 else "配額（即時觀測）"
                    parts.append(q_label + "：" + "｜".join(q_bits))
                return {
                    "ok": True,
                    "action": "autodev_status",
                    "timer_state": timer_state,
                    "idle_reason": last_dec.get("idle_reason") if last_dec else None,
                    "quota_stale": bool(q_bits and (oldest_obs is None or (time.time() - float(oldest_obs)) > 1800.0)),
                    "reply": "｜".join(parts) + "。",
                }
            finally:
                _fcntl.flock(lf.fileno(), _fcntl.LOCK_UN)

    def _resolve_context_task(self, *, channel_id, reply_to_message_id=None, prefer_active=False):
        """Resolve a task from reply-to message ID, or uniquely from most recent task."""
        if self._watched is None:
            return None, "no_watcher"
        if reply_to_message_id:
            hit = self._watched.resolve_task_by_message(reply_to_message_id)
            if hit:
                return hit, "reply_ref"
            return None, "reply_ref_not_found"
        recent = self._watched.get_recent_tasks(channel_id, limit=3)
        if not recent:
            return None, "no_recent_tasks"
        if prefer_active:
            active = [r for r in recent if str(r.get("last_state", "")).upper() in ("QUEUED", "RUNNING", "PENDING", "PAUSED")]
            if len(active) == 1:
                return {"task_id": active[0]["task_id"], "project_id": active[0]["project_id"]}, "unique_active"
            if len(active) > 1:
                return None, "ambiguous_multiple_active"
        return {"task_id": recent[0]["task_id"], "project_id": recent[0]["project_id"]}, "most_recent"

    def _lookup_task(self, project_id, task_id):
        """Canonical task lookup: uses get_task() (independent of 40-row window) before workspace()."""
        if hasattr(self.rt, "get_task"):
            try:
                row = self.rt.get_task(project_id, task_id)
                if isinstance(row, dict) and row.get("task_id"):
                    return row
            except Exception:
                pass
        try:
            ws = self.rt.workspace(project_id)
            if isinstance(ws, dict):
                return next((t for t in ws.get("tasks", []) if (t.get("task_id") or t.get("id")) == task_id), {})
        except Exception:
            pass
        return {}

    def _safe_text(self, text, max_len=300):
        s = _SECRET_REDACT.sub("[REDACTED]", str(text or ""))
        s = s.replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere").strip()
        return (s[: max_len - 3] + "...") if len(s) > max_len else s

    def _select_task_artifacts(self, task_row, project_delivs, *, version=None):
        """Return deduplicated task-scoped deliverable metadata with explicit version semantics.

        - Default (`version=None`): selects the SINGLE latest verified version per `(task_id, name)`.
        - Explicit (`version=k`): selects only version `k` (historical retrieval).
        - Legacy entries without `task_id` are included only when exact name is in `expected_artifacts`
          or `result.artifacts`, and never override a task-bound entry with the same name.
        """
        import json as _json
        tid = str(task_row.get("task_id") or task_row.get("id") or "").strip()
        allowed = set()
        raw_exp = task_row.get("expected_artifacts")
        if isinstance(raw_exp, str) and raw_exp.strip():
            try:
                parsed = _json.loads(raw_exp)
                if isinstance(parsed, list):
                    allowed.update(str(x) for x in parsed if x)
            except Exception:
                pass
        elif isinstance(raw_exp, list):
            allowed.update(str(x) for x in raw_exp if x)
        res = task_row.get("result")
        if isinstance(res, dict):
            for k in ("artifacts", "files", "deliverables"):
                vals = res.get(k)
                if isinstance(vals, list):
                    allowed.update(str(x) for x in vals if x)

        by_name_bound = {}
        legacy_by_name = {}
        for d in (project_delivs or []):
            if not isinstance(d, dict):
                continue
            name = str(d.get("name") or "")
            if not name or not self.rt._safe_deliverable_name(name):
                continue
            d_tid = str(d.get("task_id") or "").strip()
            if d_tid:
                if not tid or d_tid != tid:
                    continue
                d_ver = int(d.get("version") or 0)
                if version is not None and d_ver != int(version):
                    continue
                by_name_bound.setdefault(name, []).append(d)
            elif version is None and name in allowed:
                legacy_by_name.setdefault(name, d)

        selected = []
        for name in sorted(by_name_bound.keys()):
            cands = by_name_bound[name]
            latest = max(cands, key=lambda e: int(e.get("version") or 0))
            selected.append(latest)
        for name in sorted(legacy_by_name.keys()):
            if name not in by_name_bound:
                selected.append(legacy_by_name[name])
        return selected

    def _task_scoped_artifacts(self, task_row, project_delivs, *, version=None):
        """Return deduplicated task-scoped deliverable filenames (latest version once by default)."""
        return [str(d["name"]) for d in self._select_task_artifacts(task_row, project_delivs, version=version)]

    def _extract_requested_version(self, msg):
        """Parse an explicit artifact version number (incl. mixed CJK-English like '把完整報告v1給我')."""
        s = str(msg or "")
        m = re.search(r"第\s*(\d+)\s*版", s)
        if not m:
            # ASCII boundary (not Unicode \b, since CJK chars are \w in Python regex!)
            m = re.search(r"(?<![A-Za-z0-9_])(?:v|version\s*)(\d+)(?![A-Za-z0-9_])", s, re.I)
        return int(m.group(1)) if m else None

    def _contextual_intent(self, msg):
        """Strict, fail-safe contextual intent detection.

        State-changing actions (`pause` / `resume`) are ONLY returned for clean,
        unambiguous, single-clause affirmative utterances. Any negation, condition,
        quotation, or multi-clause conflict returns `clarify_control` (zero side effects).
        """
        raw = str(msg or "").strip()
        low = raw.lower().rstrip("。！.!? ")
        # Exact unambiguous single-clause affirmative commands only
        if low in ("那個先停", "先停", "暫停那個", "pause that", "pause it", "hold that"):
            return "pause"
        if low in ("繼續剛剛的", "繼續那個", "恢復那個", "resume that", "continue that"):
            return "resume"
        if low in ("目前進度如何", "現在進度如何", "進度如何", "進度呢", "跑完了嗎", "完成了嗎", "好了嗎", "what's the status", "any progress", "how is it going"):
            return "explain"
        # Detect any negation, condition, conflict, or quotation involving control words -> clarify (never mutate state!)
        if any(k in low for k in ("停", "暫停", "繼續", "恢復", "pause", "resume", "stop", "continue")):
            if any(
                m in low
                for m in (
                    "不", "別", "沒", "如果", "除非", "也", "但", "但是", "不過", "「", "」", '"', "'",
                    "don't", "do not", "not ", "never", "unless", "if ", "except", "but ", "however",
                )
            ):
                return "clarify_control"
            if self._classifier is not None:
                try:
                    import semantic_router as sr
                    d = sr.decide(raw, authorized_policies=("RESEARCH", "EXECUTION"), classifier=self._classifier)
                    ca = d.get("control_action")
                    if ca == "pause_preferred":
                        return "pause"
                    if ca == "resume":
                        return "resume"
                except Exception:
                    pass
            return "clarify_control"
        if any(k in low for k in ("為什麼會這樣", "這個結果為什麼", "why did this happen", "explain this result")):
            return "explain"
        _new_research_intent = any(k in low for k in (
            "寫一份", "產出", "生成", "建立", "幫我研究", "請研究", "分析一下", "調查",
            "write a ", "create a ", "generate a ", "draft a ", "new research", "investigate ",
        ))
        _retrieve_report_intent = any(k in low for k in (
            "給我", "傳給我", "把剛才", "取出", "調出", "下載", "send the", "send me",
            "give me", "fetch the", "get the", "retrieve the", "full report", "完整報告", "完整檔案",
        ))
        _report_noun = any(k in low for k in (
            "完整報告", "完整檔案", "研究報告", "剛才的報告", "剛才的研究報告",
            "full report", "send the report", "latest report", "research report",
        ))
        if _report_noun and _retrieve_report_intent and not _new_research_intent:
            return "full_report"
        if any(k in low for k in (
            "今天研究了什麼", "你今天研究了什麼", "目前在研究什麼", "你目前在研究什麼",
            "what did you research", "what are you researching",
        )):
            return "autodev_status"
        return None

    def handle_message(self, *, user_id, channel_id, text, is_dm=False, request_id=None, approval_expectation=None, reply_to_message_id=None):
        """Handle an inbound Discord message safely and return a structured reply dict."""
        ok, reason = self.authorize_event(user_id=user_id, channel_id=channel_id, is_dm=is_dm)
        if not ok:
            return {"ok": False, "error": reason, "reply": f"Denied ({reason})."}

        msg = str(text or "").strip()
        if not msg:
            return {"ok": False, "error": "empty_message", "reply": "Empty command."}

        # 1. Explicit approval command
        m_apr = _CMD_APPROVE.match(msg)
        if m_apr:
            token_id = m_apr.group(1)
            if not isinstance(approval_expectation, dict) or set(approval_expectation.keys()) != _REQUIRED_APR_KEYS:
                return {
                    "ok": False,
                    "error": "invalid_approval_context",
                    "reply": "Approval requires exact action/task/sha/scope context.",
                }
            aok, areason = self.verify_and_consume_approval(token_id, **approval_expectation)
            return {
                "ok": aok,
                "action": "approve",
                "token_id": token_id,
                "reason": areason,
                "reply": f"Approval {token_id}: {areason}.",
            }

        # 1b. Autonomous dev loop control: /autodev pause | resume | status (decoupled from dev worker imports)
        m_ad = _CMD_AUTODEV.match(msg)
        if m_ad:
            op = m_ad.group(1)
            try:
                return self._autodev_control(op)
            except Exception:
                return {"ok": False, "error": "autodev_control_failed", "reply": "暫時無法控制自動開發排程。"}

        # 2. Task control: /pause | /resume | /cancel <project_id> <task_id>
        m_ctl = _CMD_CONTROL.match(msg)
        if m_ctl:
            op, project_id, task_id = m_ctl.group(1), m_ctl.group(2), m_ctl.group(3)
            try:
                res = self.rt.control(project_id, task_id, op)
                return {"ok": True, "action": op, "project_id": project_id, "task_id": task_id, "result": res, "reply": f"{op} requested for {project_id}/{task_id}."}
            except Exception:
                return {"ok": False, "error": "control_failed", "reply": f"Control failed for {project_id}/{task_id}."}

        # 3. Status query: /status [project_id] [task_id]
        m_st = _CMD_STATUS.match(msg)
        if m_st:
            project_id = m_st.group(1) or self.config.default_project_id
            task_id = m_st.group(2)
            try:
                ws = self.rt.workspace(project_id)
                tasks = ws.get("tasks", [])
                if task_id:
                    tasks = [t for t in tasks if t.get("task_id") == task_id]
                safe_tasks = [
                    {"task_id": t.get("task_id", ""), "state": t.get("state", "UNKNOWN")}
                    for t in tasks[:5]
                ]
                # Progressive disclosure: hide raw UUIDs in overview; show exact ID when explicitly queried
                if task_id:
                    summary = [f"{t['task_id']}: {t['state']}" for t in safe_tasks]
                else:
                    summary = [f"• {friendly_state(t['state'], zh=False)}" for t in safe_tasks[:3]]
                return {"ok": True, "action": "status", "project_id": project_id, "tasks": safe_tasks, "reply": "\n".join(summary) or "No active or recent tasks right now."}
            except Exception:
                return {"ok": False, "error": "status_unavailable", "reply": "I couldn't check task status right now."}

        # Direct existing-research retrieval: runs only after owner/channel authorization,
        # never submits a new task or asks a model to reconstruct today's findings.
        import semantic_router as _sr
        if not msg.startswith("/") and _sr.is_inspection_forbidden(msg):
            return {"ok": True, "action": "explain_only", "forbid_tools": True,
                    "allow_readonly_tools": False,
                    "reply": "已遵守禁止讀取／工具的要求，未查詢主機或新增任務。"
                             if _is_zh(msg) else "No host inspection or tools requested; no task submitted."}
        if reply_to_message_id is None:
            import research_query as _rq
            if _rq.matches(msg):
                return _rq.query(msg)

        # 3b. Contextual reply-to-task control and follow-up (never converts pause -> cancel; verifies state)
        ctx_intent = self._contextual_intent(msg)
        if ctx_intent in ("ambiguous_negated", "clarify_control"):
            zh_ctx = _is_zh(msg)
            return {
                "ok": True,
                "action": "no_op_negated",
                "reply": (
                    "這句包含否定、條件或多重指令，我沒有變更任何任務狀態。請明確回覆要「暫停」或「繼續」哪一項工作。"
                    if zh_ctx
                    else "That instruction includes negation, conditions, or multiple clauses, so I did not change any task state. Please confirm clearly whether to pause or resume a specific task."
                ),
            }
        if ctx_intent == "autodev_status":
            return self._autodev_control("status")
        if ctx_intent in ("pause", "resume", "explain", "full_report"):
            zh_ctx = _is_zh(msg)
            prefer_active = ctx_intent in ("pause", "resume")
            target, how = self._resolve_context_task(
                channel_id=channel_id,
                reply_to_message_id=reply_to_message_id,
                prefer_active=prefer_active,
            )
            if not target and ctx_intent == "full_report" and reply_to_message_id is None:
                import os as _os
                from pathlib import Path as _Path
                import research_artifact_bridge as _rab
                rdir = _Path(_os.environ.get("DUO_AUTODEV_RECEIPTS_DIR") or (_Path.home() / ".duo-research" / "autodev_receipts"))
                recent = _rab.list_recent_authorized_receipts(rdir, limit=1)
                if recent:
                    fname = recent[0]["filename"]
                    rpath = _rab.resolve_authorized_receipt(rdir, fname)
                    allowed_dirs_env = _os.environ.get("DUO_ALLOWED_ARTIFACT_DIRS", "").strip()
                    allowed_dirs = tuple(d for d in allowed_dirs_env.split(_os.pathsep) if d)
                    linked = _rab.extract_explicit_artifact_path(rpath, allowed_dirs) if allowed_dirs else None
                    target_path = linked if linked is not None else rpath
                    raw = target_path.read_bytes()
                    sha = hashlib.sha256(raw).hexdigest()
                    src_kind = "linked_full_report" if linked is not None else "execution_receipt"
                    kind_label_zh = "完整研究報告" if src_kind == "linked_full_report" else "執行摘要收據（非完整報告）"
                    kind_label_en = "full research report" if src_kind == "linked_full_report" else "execution receipt (not a full report)"
                    return {
                        "ok": True,
                        "action": "context_full_report",
                        "resolved_by": "latest_authorized_research_receipt",
                        "source_kind": src_kind,
                        "deliver_attachments": True,
                        "artifacts": [fname],
                        "attachments": [{"filename": fname, "bytes": raw, "sha256": sha}],
                        "reply": (
                            f"這是最新的授權{kind_label_zh} `{fname}`（{len(raw)} bytes，sha256 `{sha[:12]}`）。"
                            if zh_ctx
                            else f"Here is the latest authorized {kind_label_en} `{fname}` ({len(raw)} bytes, sha256 `{sha[:12]}`)."
                        ),
                    }
            if not target:
                hint = (
                    "目前有多項或無法確定指的是哪一項工作，請直接回覆該任務通知後再說一次。"
                    if zh_ctx
                    else "I'm not sure which task you mean — please reply directly to that task's notification and try again."
                )
                return {"ok": False, "error": f"context_unresolved:{how}", "action": f"context_{ctx_intent}", "reply": hint}
            pid, tid = target["project_id"], target["task_id"]
            if ctx_intent in ("pause", "resume"):
                try:
                    res = self.rt.control(pid, tid, ctx_intent)
                    t_chk = self._lookup_task(pid, tid)
                    actual_state = str(t_chk.get("state") or t_chk.get("status") or res or "").upper()
                    expected_ok = (
                        actual_state == "PAUSED" if ctx_intent == "pause" else actual_state in ("QUEUED", "RUNNING", "DISPATCHED")
                    )
                    if not expected_ok:
                        return {
                            "ok": False,
                            "error": "state_verification_failed",
                            "action": ctx_intent,
                            "project_id": pid,
                            "task_id": tid,
                            "actual_state": actual_state,
                            "reply": (
                                f"已送出控制，但目前狀態仍為「{friendly_state(actual_state, zh=True)}」，請稍後確認。"
                                if zh_ctx
                                else f"Control was sent, but the task state is currently {actual_state} — please double-check shortly."
                            ),
                        }
                    reply = (
                        f"已確認{('暫停' if ctx_intent == 'pause' else '恢復')}這項工作（不會自動取消）。"
                        if zh_ctx
                        else f"Confirmed {'paused' if ctx_intent == 'pause' else 'resumed'} that task (never converted to cancel)."
                    )
                    return {"ok": True, "action": ctx_intent, "project_id": pid, "task_id": tid, "resolved_by": how, "actual_state": actual_state, "result": res, "reply": reply}
                except Exception as exc:
                    err_s = str(exc)
                    if ctx_intent == "pause":
                        cur = self._lookup_task(pid, tid)
                        cur_state = str(cur.get("state") or cur.get("status") or "").upper()
                        if cur_state == "COMPLETED":
                            return {
                                "ok": False,
                                "error": "task_already_completed",
                                "project_id": pid,
                                "task_id": tid,
                                "actual_state": cur_state,
                                "reply": (
                                    "這項工作已經完成，無需暫停。"
                                    if zh_ctx
                                    else "That task has already completed, so there's nothing to pause."
                                ),
                            }
                        if cur_state in ("FAILED", "CANCELLED"):
                            return {
                                "ok": False,
                                "error": f"task_already_{cur_state.lower()}",
                                "project_id": pid,
                                "task_id": tid,
                                "actual_state": cur_state,
                                "reply": (
                                    f"這項工作已經結束（{friendly_state(cur_state, zh=True)}），無法暫停。"
                                    if zh_ctx
                                    else f"That task has already ended ({cur_state}), so it cannot be paused."
                                ),
                            }
                        if cur_state == "PAUSED":
                            return {
                                "ok": True,
                                "action": "pause",
                                "project_id": pid,
                                "task_id": tid,
                                "actual_state": cur_state,
                                "reply": "這項工作目前已經是暫停狀態。" if zh_ctx else "That task is already paused.",
                            }
                        if cur_state in ("RUNNING", "DISPATCHED"):
                            return {
                                "ok": False,
                                "error": "pause_unavailable_while_running",
                                "detail": err_s[:160],
                                "project_id": pid,
                                "task_id": tid,
                                "actual_state": cur_state,
                                "reply": (
                                    "執行中的任務目前無法直接暫停，我不會自動取消。請問你是否確定要取消這項工作？"
                                    if zh_ctx
                                    else "This task cannot be paused while actively running, and I will not cancel it automatically. Would you like me to cancel it instead?"
                                ),
                            }
                        return {
                            "ok": False,
                            "error": "control_failed",
                            "detail": err_s[:160],
                            "project_id": pid,
                            "task_id": tid,
                            "actual_state": cur_state or "UNKNOWN",
                            "reply": (
                                "目前無法確認並暫停這項工作，我沒有取消它，請稍後再試。"
                                if zh_ctx
                                else "I couldn't pause that task right now (and did not cancel it). Please try again shortly."
                            ),
                        }
                    return {"ok": False, "error": "control_failed", "reply": "暫時無法控制這項工作。" if zh_ctx else "I couldn't update that task right now."}
            try:
                t_row = self._lookup_task(pid, tid)
                state_txt = friendly_state(t_row.get("state") or t_row.get("status") or "UNKNOWN", zh=zh_ctx)
                if ctx_intent == "explain":
                    raw_summary = t_row.get("summary") or t_row.get("result") or t_row.get("error") or ""
                    if isinstance(raw_summary, dict):
                        raw_summary = raw_summary.get("finding") or raw_summary.get("summary") or raw_summary.get("output") or ""
                    safe_detail = self._safe_text(raw_summary, max_len=300)
                    detail = f"：{safe_detail}" if safe_detail else "。"
                    return {
                        "ok": True,
                        "action": "explain_result",
                        "project_id": pid,
                        "task_id": tid,
                        "resolved_by": how,
                        "reply": (f"這項工作目前狀態是「{state_txt}」{detail}" if zh_ctx else f"That task is currently {state_txt}{detail}"),
                    }
                delivs = []
                deliv_err = None
                if hasattr(self.rt, "deliverables"):
                    try:
                        try:
                            delivs = self.rt.deliverables(pid, task_id=tid) or []
                        except TypeError:
                            delivs = self.rt.deliverables(pid) or []
                    except Exception as exc:
                        deliv_err = type(exc).__name__
                if deliv_err is not None:
                    return {
                        "ok": False,
                        "error": "deliverables_lookup_failed",
                        "detail": deliv_err,
                        "project_id": pid,
                        "task_id": tid,
                        "reply": (
                            "目前無法查詢這項工作的報告檔案清單，請稍後再試。"
                            if zh_ctx
                            else "I couldn't query the report list for that task right now. Please try again shortly."
                        ),
                    }
                req_ver = self._extract_requested_version(msg)
                art_meta = self._select_task_artifacts(t_row, delivs, version=req_ver)
                if req_ver is not None and not art_meta:
                    return {
                        "ok": False,
                        "error": "artifact_version_not_found",
                        "project_id": pid,
                        "task_id": tid,
                        "requested_version": req_ver,
                        "artifact_meta": [],
                        "artifacts": [],
                        "deliver_attachments": False,
                        "reply": (
                            f"找不到這項工作的第 {req_ver} 版報告，我不會自動改傳其他版本。"
                            if zh_ctx
                            else f"Version {req_ver} of that report was not found, and I will not silently substitute another version."
                        ),
                    }
                names = [str(d["name"]) for d in art_meta]
                ver_label = f"（第 {req_ver} 版）" if req_ver is not None else ""
                reply = (
                    (f"這項工作的完整報告檔案{ver_label}：" + "、".join(names) if names else f"這項工作目前狀態為「{state_txt}」，尚無屬於此任務的報告附件。")
                    if zh_ctx
                    else (f"Full report files for this task{(' (v' + str(req_ver) + ')') if req_ver is not None else ''}: " + ", ".join(names) if names else f"That task is {state_txt} with no report attachment scoped to this task yet.")
                )
                return {"ok": True, "action": "full_report", "project_id": pid, "task_id": tid, "resolved_by": how, "requested_version": req_ver, "artifacts": names, "artifact_meta": art_meta, "deliver_attachments": bool(names), "reply": reply}
            except Exception:
                return {"ok": False, "error": "context_lookup_failed", "reply": "暫時無法讀取該任務資訊。" if zh_ctx else "I couldn't retrieve details for that task right now."}

        # 4. Natural-language activity report queries (shared guard: never intercept explicit tasks or no-inspect requests)
        try:
            import activity_report as ar
            import semantic_router as sr
            if (
                not sr.is_inspection_forbidden(msg)
                and not sr.is_explicit_task_request(msg)
                and ar.is_activity_query(msg)
            ):
                win = ar.detect_window(msg)
                data = ar.collect_activity(win)
                return {
                    "ok": True,
                    "action": "activity_report",
                    "window": win,
                    "reply": ar.format_report(data, zh=_is_zh(msg)),
                }
        except Exception:
            pass

        # 5. Natural-language task submission: /task <project_id> <instruction> OR plain text
        m_task = _CMD_TASK.match(msg)
        if m_task:
            project_id, instruction = m_task.group(1), m_task.group(2).strip()
        else:
            project_id, instruction = self.config.default_project_id, msg

        zh = _is_zh(instruction)
        is_sys = project_id == execution_policy.SYSTEM_INSPECTION_SCOPE
        authorized_policies = ("RESEARCH",) if is_sys else ("RESEARCH", "EXECUTION")
        import semantic_router as sr
        try:
            decision = sr.decide(instruction, authorized_policies=authorized_policies, classifier=self._classifier)
        except Exception:
            decision = sr.decide(instruction, authorized_policies=authorized_policies, classifier=None)
        if is_sys:
            fast_policy = execution_policy.route_instruction(instruction, authorized_policies=authorized_policies)
            if (
                decision.get("intent") in ("modify", "evolve")
                or fast_policy["execution_policy"] != "RESEARCH"
            ):
                reply_txt = (
                    "目前這個對話只能幫你做唯讀檢查與整理報告，沒辦法直接修改系統。可以跟我說你想檢查什麼嗎？"
                    if zh
                    else "Here I can run read-only checks and prepare reports, but I can't modify files or settings directly. What would you like me to check?"
                )
                return {
                    "ok": False,
                    "error": "readonly_inspection_required",
                    "reply": reply_txt,
                }
        if decision.get("forbid_tools"):
            return {
                "ok": True,
                "action": "explain_only",
                "forbid_tools": True,
                "allow_readonly_tools": False,
                "reply": (
                    "收到，這題我只做說明，不會讀取主機或呼叫工具。"
                    if zh
                    else "Understood — I'll explain only without inspecting your host or running tools."
                ),
            }
        if decision.get("control_action") == "pause_preferred":
            return {
                "ok": True,
                "action": "control_hint",
                "control_action": "pause_preferred",
                "reply": (
                    "收到，會優先嘗試暫停。請指定要停哪一項工作（回覆該通知或用 `/pause`）。"
                    if zh
                    else "Got it — I'll prefer pausing first. Please reply to the specific task notification (or use `/pause`)."
                ),
            }
        req_id = request_id or f"discord-{secrets.token_hex(6)}"

        if is_sys:
            if decision["execution_policy"] != "RESEARCH" or not decision["allow_readonly_tools"]:
                reply_txt = (
                    "目前這個對話只能幫你做唯讀檢查與整理報告，沒辦法直接修改系統。可以跟我說你想檢查什麼嗎？"
                    if zh
                    else "Here I can run read-only checks and prepare reports, but I can't modify files or settings directly. What would you like me to check?"
                )
                return {
                    "ok": False,
                    "error": "readonly_inspection_required",
                    "reply": reply_txt,
                }
            submit_project = None
        else:
            submit_project = project_id

        try:
            task_id = self.rt.submit(
                submit_project,
                instruction,
                request_id=req_id,
                system_inspection=is_sys,
                allow_readonly_tools=bool(decision["allow_readonly_tools"]),
            )
            ack = (
                "已收到，正在幫你處理，完成後會直接把結果與檔案傳到這裡。"
                if zh
                else "Got it — I'm on it and will share the result here as soon as it's ready."
            )
            return {
                "ok": True,
                "action": "submit",
                "project_id": project_id,
                "task_id": task_id,
                "allow_readonly_tools": bool(decision["allow_readonly_tools"]),
                "reply": ack,
            }
        except Exception:
            err_txt = "這個請求暫時無法執行，請換個方式描述或稍後再試。" if zh else "I couldn't start that request right now. Could you rephrase or try again shortly?"
            return {"ok": False, "error": "submit_rejected", "reply": err_txt}

    def format_notification(self, *, event_key, level, summary, task_id=None, artifacts=(), show_task_id=False):
        """Rate-limited, deduplicated, redacted notification formatter (hides raw IDs by default)."""
        now = float(self._clock())
        safe_summary = _SECRET_REDACT.sub("[REDACTED]", str(summary or ""))
        safe_summary = safe_summary.replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere")
        if len(safe_summary) > 1200:
            safe_summary = safe_summary[:1197] + "..."
        safe_artifacts = [name for name in artifacts if self.rt._safe_deliverable_name(str(name))]
        payload_hash = hashlib.sha256(f"{level}|{safe_summary}|{task_id}|{safe_artifacts}".encode("utf-8")).hexdigest()
        with self._lock:
            prev = self._last_notify.get(event_key)
            if prev is not None:
                prev_ts, prev_hash = prev
                if prev_hash == payload_hash and (now - prev_ts) < self.config.min_notify_interval_s:
                    return None
            self._last_notify[event_key] = (now, payload_hash)
        prefix = {"milestone": "[Milestone]", "completed": "[Done]", "blocker": "[Needs Attention]", "approval": "[Approval Needed]"}.get(level, "[Info]")
        lines = [f"{prefix} {safe_summary}"]
        if show_task_id and task_id:
            lines.append(f"Task: `{str(task_id)}`")
        if safe_artifacts:
            lines.append("Files: " + ", ".join(safe_artifacts))
        return "\n".join(lines)

    def forget_notification(self, event_key):
        """Remove a cached dedup entry after a failed delivery so the next retry can send."""
        with self._lock:
            self._last_notify.pop(event_key, None)
