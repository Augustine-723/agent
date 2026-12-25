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


class SQLiteWatchedTasks:
    """Restart-safe queue of accepted Discord tasks awaiting automatic terminal result/artifact delivery."""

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
                    updated_at INTEGER NOT NULL
                )"""
            )
            con.commit()
        finally:
            con.close()

    def watch(self, task_id, project_id, channel_id, reply_message_id=None, now_ts=None):
        ts = int(time.time() if now_ts is None else now_ts)
        con = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            con.execute(
                """INSERT OR IGNORE INTO discord_watched_tasks
                   (task_id, project_id, channel_id, reply_message_id, last_state, delivered, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'QUEUED', 0, ?, ?)""",
                (str(task_id), str(project_id), str(channel_id), str(reply_message_id or ""), ts, ts),
            )
            con.commit()
        finally:
            con.close()

    def list_pending(self):
        con = sqlite3.connect(self.db_path, timeout=10.0)
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute(
                "SELECT task_id, project_id, channel_id, reply_message_id, last_state FROM discord_watched_tasks WHERE delivered=0 ORDER BY created_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            con.close()

    def update_state(self, task_id, state, now_ts=None):
        ts = int(time.time() if now_ts is None else now_ts)
        con = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            con.execute(
                "UPDATE discord_watched_tasks SET last_state=?, updated_at=? WHERE task_id=?",
                (str(state), ts, str(task_id)),
            )
            con.commit()
        finally:
            con.close()

    def mark_delivered(self, task_id, final_state, now_ts=None):
        ts = int(time.time() if now_ts is None else now_ts)
        con = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            cur = con.execute(
                "UPDATE discord_watched_tasks SET last_state=?, delivered=1, updated_at=? WHERE task_id=? AND delivered=0",
                (str(final_state), ts, str(task_id)),
            )
            con.commit()
            return cur.rowcount == 1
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

    def __init__(self, config: DiscordAuthConfig, *, runtime_mod=None, clock=None, approval_store=None):
        self.config = config
        self.rt = runtime_mod if runtime_mod is not None else runtime19
        self._clock = clock if clock is not None else time.time
        self._lock = threading.Lock()
        self._store = approval_store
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

    def handle_message(self, *, user_id, channel_id, text, is_dm=False, request_id=None, approval_expectation=None):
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

        # 1b. Autonomous dev loop control: /autodev pause | resume | status
        m_ad = _CMD_AUTODEV.match(msg)
        if m_ad:
            op = m_ad.group(1)
            try:
                import autonomous_dev_loop as adl
                if op == "pause":
                    adl.set_paused(True)
                    return {"ok": True, "action": "autodev_pause", "reply": "已暫停自動開發排程（不會再啟動新回合）。"}
                if op == "resume":
                    adl.set_paused(False)
                    return {"ok": True, "action": "autodev_resume", "reply": "已恢復自動開發排程。"}
                with adl._ctl_lock(adl.DEFAULT_LOCK, adl.fcntl.LOCK_SH):
                    st = adl._read_json(adl.DEFAULT_STATE, {"paused": False, "sessions": []})
                    bl = adl._read_json(adl.DEFAULT_BACKLOG, {"objectives": []})
                pend = sum(1 for o in bl.get("objectives", []) if o.get("status") == "pending")
                comp_n = sum(1 for o in bl.get("objectives", []) if o.get("status") == "completed")
                mode = "已暫停" if st.get("paused") else ("待命中" if pend == 0 else "運行中")
                return {
                    "ok": True,
                    "action": "autodev_status",
                    "reply": f"自動開發狀態：{mode}（已完成 {comp_n} 項、待處理 {pend} 項）。",
                }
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

        # 4. Natural-language activity report queries (no special slash command required)
        try:
            import activity_report as ar
            if ar.is_activity_query(msg):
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
        decision = execution_policy.route_instruction(instruction, authorized_policies=authorized_policies)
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
