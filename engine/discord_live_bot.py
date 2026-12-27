"""Bidirectional Discord Companion runner connected to the canonical DuoAI HTTP API.

Safety invariants:
- Never prints or logs bot tokens or approval secrets.
- Uses its own SQLite DB ONLY for approval nonces & inbound message deduplication
  (never touches production studio.sqlite write locks directly).
- Routes submit/control/workspace calls over localhost HTTP to the authorized DuoAI /runtime19 API
  so Discord commands hit the exact same live runtime as the web UI (no disconnected task system).
- Does NOT touch or modify duo-luna.service / duo-luna.timer (which uses guilds-only oneshot polling).
- Sends replies strictly with discord.AllowedMentions.none().
"""
import argparse
import asyncio
import hashlib
import inspect
import io
import json
from pathlib import Path
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

import discord_companion as dc
import discord_transport as dt
import runtime19


class HttpRuntimeClient:
    """Thin localhost HTTP adapter implementing the runtime19 methods used by DiscordCompanion."""

    def __init__(self, base_url="http://127.0.0.1:18747", timeout_s=15.0):
        self.base_url = base_url.rstrip("/")
        self.timeout_s = float(timeout_s)

    def _call(self, payload):
        url = f"{self.base_url}/runtime19"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Origin": self.base_url,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:240]
            raise RuntimeError(f"runtime HTTP {exc.code}: {detail}") from exc
        if "error" in body and body["error"]:
            raise RuntimeError(str(body["error"]))
        return body.get("answer")

    def workspace(self, project_id=None, *, after_seq=None, limit=40):
        payload = {"action": "workspace", "project_id": project_id, "limit": int(limit)}
        if after_seq is not None:
            payload["after_seq"] = int(after_seq)
        return self._call(payload)

    def get_task(self, project_id, task_id):
        """Optional direct task lookup fallback when a task ages out of workspace()'s recent window."""
        try:
            res = self._call({"action": "get_task", "project_id": project_id, "task_id": task_id})
            if isinstance(res, dict):
                return res.get("task") if isinstance(res.get("task"), dict) else (res if res.get("task_id") else None)
            return None
        except Exception:
            return None

    def submit(self, project_id, instruction, *, request_id, system_inspection=False, allow_readonly_tools=False):
        return self._call({
            "action": "submit",
            "project_id": project_id,
            "instruction": instruction,
            "request_id": request_id,
            "system_inspection": bool(system_inspection),
            "allow_readonly_tools": bool(allow_readonly_tools),
        })

    def control(self, project_id, task, operation):
        return self._call({
            "action": "control",
            "project_id": project_id,
            "task": task,
            "operation": operation,
        })

    def deliverables(self, project_id, *, task_id=None):
        """List deliverables for a project; propagates HTTP/transport errors (never masks 503 as [])."""
        payload = {"action": "deliverables", "project_id": project_id}
        if task_id is not None:
            payload["task_id"] = str(task_id)
        res = self._call(payload)
        if isinstance(res, list):
            return res
        if isinstance(res, dict) and isinstance(res.get("deliverables"), list):
            return res["deliverables"]
        raise RuntimeError(f"invalid deliverables response type: {type(res).__name__}")

    def register_deliverable_bytes(self, project_id, task_id, name, blob):
        import base64
        b64 = base64.b64encode(bytes(blob)).decode("ascii")
        return self._call({
            "action": "register_deliverable_bytes",
            "project_id": project_id,
            "task_id": task_id,
            "name": name,
            "content_b64": b64,
        })

    def fetch_artifact_bytes(self, project_id, name, *, task_id=None, version=None, expected_sha256=None, max_bytes=8 * 1024 * 1024):
        """Fetch a SHA-256-verified deliverable over localhost HTTP preserving task/version identity."""
        import hashlib
        safe = str(name or "").strip()
        if not self._safe_deliverable_name(safe):
            return None
        q = {"project": str(project_id), "name": safe}
        if task_id is not None:
            q["task"] = str(task_id)
        if version is not None:
            q["version"] = str(version)
        if expected_sha256:
            q["sha256"] = str(expected_sha256)
        qs = urllib.parse.urlencode(q)
        url = f"{self.base_url}/artifact?{qs}"
        req = urllib.request.Request(url, headers={"Origin": self.base_url}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                hdr_sha = resp.headers.get("X-Artifact-SHA256")
                data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                return None
            actual_sha = hashlib.sha256(data).hexdigest()
            if expected_sha256 and actual_sha != str(expected_sha256):
                return None
            if hdr_sha and actual_sha != hdr_sha:
                return None
            return data
        except Exception:
            return None

    @staticmethod
    def _safe_deliverable_name(name):
        return runtime19._safe_deliverable_name(name)


_TERMINAL_STATES = frozenset({"COMPLETED", "FAILED", "CANCELLED", "CANCELED", "BLOCKED", "TIMED_OUT"})


class PreAcceptError(Exception):
    """Explicit error indicating a send was rejected before receiver acceptance."""

    non_accepted = True


def _is_confirmed_non_acceptance(exc):
    """Return True ONLY when the receiver definitely did NOT accept the message.

    Safe to retry on the next tick without external reconciliation:
    - ConnectionRefusedError (never connected)
    - Explicit PreAcceptError (instance or class named PreAcceptError)
    - Explicit exc.non_accepted is True
    - HTTP 429 rate-limit rejection
    """
    if isinstance(exc, (ConnectionRefusedError, PreAcceptError)):
        return True
    if getattr(exc, "non_accepted", False) is True:
        return True
    if type(exc).__name__ == "PreAcceptError":
        return True
    for attr in ("status", "code", "status_code"):
        if getattr(exc, attr, None) == 429:
            return True
    return False


def _is_ambiguous_send_error(exc):
    """Return True when an exception leaves delivery outcome uncertain (fail-closed).

    Only explicitly confirmed non-acceptance errors are safe to retry without reconciliation.
    Timeouts, mid-stream ConnectionError/BrokenPipeError/OSError, HTTP 502/503/504, and
    unknown exceptions MUST enter PENDING_VERIFY.
    """
    return not _is_confirmed_non_acceptance(exc)


def _extract_message_id(send_result):
    """Extract a receipt message_id string from send_fn return value if present."""
    if send_result is None:
        return None
    if isinstance(send_result, (str, int)):
        val = str(send_result).strip()
        return val or None
    if isinstance(send_result, dict):
        for key in ("message_id", "id", "receipt_id"):
            val = send_result.get(key)
            if val is not None and str(val).strip():
                return str(val).strip()
        return None
    for attr in ("message_id", "id"):
        val = getattr(send_result, attr, None)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _parse_absence_scope(scope):
    """Extract exact channel and task tokens from a scan provenance scope string.

    Supports formats like:
      - 'ch:123/task:task-1'
      - 'channel:123/task:task-1'
      - 'channel:123'
      - 'chan-priv/done-task-A'
    Never falls back to substring matching.
    """
    channel_tokens = set()
    task_tokens = set()
    for part in re.split(r"[/,;\s]+", scope):
        token = part.strip()
        if not token:
            continue
        low = token.lower()
        if low.startswith("channel:"):
            val = token[len("channel:"):].strip()
            if val:
                channel_tokens.add(val)
        elif low.startswith("ch:"):
            val = token[len("ch:"):].strip()
            if val:
                channel_tokens.add(val)
        elif low.startswith("task:"):
            val = token[len("task:"):].strip()
            if val:
                task_tokens.add(val)
        elif low.startswith("done-"):
            val = token[len("done-"):].strip()
            if val:
                task_tokens.add(val)
        elif ":" not in token:
            channel_tokens.add(token)
            task_tokens.add(token)
    return channel_tokens, task_tokens


def _has_verifiable_absence_provenance(
    outcome,
    *,
    expected_channel_id=None,
    expected_task_id=None,
    min_checked_at=None,
):
    """Require structured, fresh, scope-matched scan provenance before treating not-found as authoritative.

    A bare authoritative=True boolean, stale scan, or wrong-channel/wrong-task scope is NOT sufficient proof of non-delivery.
    """
    prov = outcome.get("scan_provenance")
    if not isinstance(prov, dict):
        return False
    checked_at = prov.get("checked_at")
    if not isinstance(checked_at, (int, float)) or isinstance(checked_at, bool) or checked_at <= 0:
        return False
    if min_checked_at is not None and checked_at <= min_checked_at:
        return False
    scope = str(prov.get("scope") or "").strip()
    if not scope:
        return False
    channel_tokens, task_tokens = _parse_absence_scope(scope)
    if expected_channel_id is not None and str(expected_channel_id).strip() not in channel_tokens:
        return False
    if expected_task_id is not None and str(expected_task_id).strip() not in task_tokens:
        return False
    return (
        prov.get("complete_scan") is True
        and prov.get("permission_ok") is True
        and str(prov.get("consistency") or "").strip().lower() == "strong"
    )


def _parse_reconcile_outcome(
    outcome,
    *,
    expected_channel_id=None,
    expected_task_id=None,
    min_checked_at=None,
):
    """Normalize reconcile_fn return value into ('found'|'absent'|'unknown', message_id_or_None).

    Safety invariant: NEVER treat an arbitrary False, 'not_found', bare
    authoritative=True flag, or unverified {'found': False} as proof of
    non-delivery. Only an explicit dict with found=False/status in
    ('not_found','absent'), clean error flags, AND structured scan_provenance
    (complete_scan, permission_ok, consistency='strong', scope, checked_at)
    may return 'absent'.
    """
    if isinstance(outcome, dict):
        status_val = str(outcome.get("status") or "").strip().lower()
        mid = _extract_message_id(outcome)
        if outcome.get("found") is True or status_val == "found" or mid:
            return "found", mid or "reconciled"
        if status_val in (
            "incomplete_visibility",
            "delayed_consistency",
            "permission_error",
            "inconclusive",
            "unknown",
            "pending",
            "error",
        ):
            return "unknown", None
        if outcome.get("found") is False or status_val in ("not_found", "absent"):
            if (
                outcome.get("authoritative") is True
                and not outcome.get("incomplete")
                and not outcome.get("delayed")
                and not outcome.get("permission_error")
                and not outcome.get("error")
                and _has_verifiable_absence_provenance(
                    outcome,
                    expected_channel_id=expected_channel_id,
                    expected_task_id=expected_task_id,
                    min_checked_at=min_checked_at,
                )
            ):
                return "absent", None
            return "unknown", None
        return "unknown", None
    if isinstance(outcome, str):
        val = outcome.strip()
        if not val or val.lower() in ("not_found", "absent", "unknown", "pending", "error", "inconclusive"):
            return "unknown", None
        return "found", val
    return "unknown", None


async def _maybe_await(fn, *args, **kwargs):
    res = fn(*args, **kwargs)
    if inspect.isawaitable(res):
        return await res
    return res


_REQUIRED_WATCHER_METHODS = (
    "list_pending",
    "update_state",
    "expire_stale_leases",
    "claim_for_delivery",
    "mark_delivered",
    "mark_pending_verify",
    "mark_pending_retry",
    "mark_blocked_artifact",
    "mark_blocked_lookup",
)


def _validate_watcher_contract(watcher):
    """Fail fast if watcher lacks mandatory atomic durable outbox methods."""
    missing = [m for m in _REQUIRED_WATCHER_METHODS if not callable(getattr(watcher, m, None))]
    if missing:
        raise TypeError(
            f"watcher is missing required durable outbox methods: {', '.join(missing)}"
        )


async def _lookup_task_with_reason(rt, project_id, task_id, ws_cache):
    """Find a task in cached workspace() first, then fall back to direct lookup methods.

    Returns (task_dict_or_None, block_reason_or_None).
    """
    if project_id not in ws_cache:
        ws_cache[project_id] = await asyncio.to_thread(rt.workspace, project_id)
    tasks = (ws_cache[project_id] or {}).get("tasks", [])
    match = next((t for t in tasks if isinstance(t, dict) and t.get("task_id") == task_id), None)
    if match is not None:
        return match, None
    saw_direct_method = False
    errors = []
    for attr in ("get_task", "task", "lookup_task"):
        fn = getattr(rt, attr, None)
        if not callable(fn):
            continue
        saw_direct_method = True
        try:
            res = await asyncio.to_thread(fn, project_id, task_id)
        except Exception as exc:
            errors.append(f"{attr}:{type(exc).__name__}")
            continue
        if isinstance(res, dict):
            if res.get("task_id") == task_id:
                return res, None
            inner = res.get("task")
            if isinstance(inner, dict) and inner.get("task_id") == task_id:
                return inner, None
    if not saw_direct_method:
        return None, "task_not_in_workspace_and_no_direct_lookup"
    if errors:
        return None, f"direct_lookup_error:{','.join(errors)}"
    return None, "task_not_found_in_workspace_or_direct_lookup"


async def _resolve_artifacts(rt, proj, raw_arts, file_factory, *, task_id=None):
    """Fetch and verify all declared deliverables, preserving task/version/SHA-256 identity.

    Contract:
      - Rejects ANY entry whose explicit `task_id` conflicts with watcher `task_id`.
      - Deduplicates multi-version entries for the same `(task_id, name)` to the SINGLE
        latest version (consistent with DiscordCompanion._select_task_artifacts).
      - Never silently skips a required artifact or substitutes an unbound legacy file.
    """
    files = []
    manifest = []
    expected_tid = str(task_id or "").strip() or None

    # Pre-validate entries, detect order-independent digest conflicts (A4),
    # and deduplicate multi-version dicts to single latest version per name (A2).
    normalized = []
    latest_ver_by_name = {}
    sha_by_key = {}
    for entry in (raw_arts or []):
        if isinstance(entry, dict):
            aname = str(entry.get("name") or "").strip()
            required = bool(entry.get("required", True))
            expected_sha = str(entry.get("sha256") or entry.get("expected_sha256") or "").strip().lower() or None
            expected_size = entry.get("size")
            allow_empty = bool(entry.get("allow_empty", False))
            raw_entry_tid = str(entry.get("task_id") or "").strip() or None
            # A1: Reject conflicting task_id BEFORE any fetch or delivery!
            if raw_entry_tid and expected_tid and raw_entry_tid != expected_tid:
                manifest.append({"name": aname, "status": "task_id_mismatch", "required": True, "entry_task_id": raw_entry_tid, "expected_task_id": expected_tid})
                return [], manifest, f"artifact_task_id_mismatch:{aname}"
            entry_tid = raw_entry_tid or expected_tid
            entry_ver = entry.get("version")
            if entry_ver is not None:
                try:
                    entry_ver = int(entry_ver)
                except Exception:
                    manifest.append({"name": aname, "status": "invalid_version", "required": True})
                    return [], manifest, f"invalid_artifact_version:{aname}"
            # A4: Order-independent conflicting SHA-256 rejection for same (task_id, name, version)
            if aname and expected_sha:
                dkey = (entry_tid, aname, entry_ver)
                prev_sha = sha_by_key.get(dkey)
                if prev_sha is not None and prev_sha != expected_sha:
                    manifest.append({"name": aname, "status": "digest_conflict", "required": True, "task_id": entry_tid, "version": entry_ver})
                    return [], manifest, f"artifact_digest_conflict:{aname}"
                sha_by_key[dkey] = expected_sha
            item = {
                "aname": aname, "required": required, "expected_sha": expected_sha,
                "expected_size": expected_size, "allow_empty": allow_empty,
                "entry_tid": entry_tid, "entry_ver": entry_ver,
            }
            if aname and entry_ver is not None:
                prev = latest_ver_by_name.get(aname)
                if prev is None or entry_ver > prev:
                    latest_ver_by_name[aname] = entry_ver
            normalized.append(item)
        elif isinstance(entry, str):
            aname = entry.strip()
            normalized.append({
                "aname": aname, "required": True, "expected_sha": None,
                "expected_size": None, "allow_empty": False,
                "entry_tid": expected_tid, "entry_ver": None,
            })
        else:
            manifest.append({"name": "", "status": "malformed_entry", "required": True})
            return [], manifest, "malformed_artifact_entry"

    # Keep only the single latest versioned entry per name; drop unversioned duplicates of the same name
    deduped = []
    seen_versioned = set()
    seen_unversioned = set()
    for item in normalized:
        aname = item["aname"]
        ver = item["entry_ver"]
        if aname and aname in latest_ver_by_name:
            if ver is None or ver != latest_ver_by_name[aname] or aname in seen_versioned:
                continue
            seen_versioned.add(aname)
        elif aname:
            if aname in seen_unversioned:
                continue
            seen_unversioned.add(aname)
        deduped.append(item)

    for item in deduped:
        aname = item["aname"]
        required = item["required"]
        expected_sha = item["expected_sha"]
        expected_size = item["expected_size"]
        allow_empty = item["allow_empty"]
        entry_tid = item["entry_tid"]
        entry_ver = item["entry_ver"]
        if not aname:
            manifest.append({"name": "", "status": "missing_name", "required": required})
            if required:
                return [], manifest, "missing_artifact_name"
            continue
        safe = rt._safe_deliverable_name(aname)
        if not safe:
            manifest.append({"name": aname, "status": "unsafe_name", "required": required})
            if required:
                return [], manifest, f"unsafe_artifact_name:{aname}"
            continue
        if entry_tid is not None or entry_ver is not None or expected_sha is not None:
            try:
                blob = await asyncio.to_thread(
                    rt.fetch_artifact_bytes,
                    proj,
                    aname,
                    task_id=entry_tid,
                    version=entry_ver,
                    expected_sha256=expected_sha,
                )
            except TypeError:
                # Strict fail-closed: legacy client cannot prove task-bound identity
                if entry_tid is not None:
                    manifest.append({"name": aname, "status": "identity_unsupported", "required": required})
                    if required:
                        return [], manifest, f"artifact_identity_unsupported:{aname}"
                    continue
                blob = await asyncio.to_thread(rt.fetch_artifact_bytes, proj, aname)
        else:
            blob = await asyncio.to_thread(rt.fetch_artifact_bytes, proj, aname)
        if blob is None:
            manifest.append({"name": aname, "status": "missing", "required": required})
            if required:
                return [], manifest, f"missing_artifact:{aname}"
            continue
        if not isinstance(blob, (bytes, bytearray)):
            manifest.append({"name": aname, "status": "invalid_type", "required": required, "type": type(blob).__name__})
            if required:
                return [], manifest, f"invalid_artifact_type:{aname}:{type(blob).__name__}"
            continue
        blob = bytes(blob)
        if len(blob) == 0 and not (allow_empty or expected_size == 0):
            manifest.append({"name": aname, "status": "empty", "required": required, "size": 0})
            if required:
                return [], manifest, f"empty_artifact:{aname}"
            continue
        actual_sha = hashlib.sha256(blob).hexdigest()
        if expected_sha and actual_sha != expected_sha:
            manifest.append({"name": aname, "status": "sha256_mismatch", "required": required, "sha256": actual_sha})
            if required:
                return [], manifest, f"artifact_sha256_mismatch:{aname}"
            continue
        if isinstance(expected_size, int) and len(blob) != expected_size:
            manifest.append({"name": aname, "status": "size_mismatch", "required": required, "size": len(blob)})
            if required:
                return [], manifest, f"artifact_size_mismatch:{aname}"
            continue
        manifest.append({"name": aname, "status": "ok", "size": len(blob), "sha256": actual_sha})
        files.append(file_factory(blob, aname) if file_factory else (blob, aname))
    return files, manifest, None


async def process_pending_deliveries(
    *,
    watcher,
    rt,
    comp,
    send_fn,
    file_factory=None,
    reconcile_fn=None,
    lease_owner="delivery-worker",
    lease_s=60,
    now_ts=None,
):
    """Process one pass over pending watched tasks using a durable outbox state machine.

    Delivery invariants:
    - Each task is isolated so one failure cannot block delivery of other tasks.
    - Before calling send_fn, a task is atomically leased in SQLite (IN_FLIGHT).
      Expired IN_FLIGHT leases transition to PENDING_VERIFY instead of blind resend.
    - A task is marked delivered in SQLite ONLY AFTER send_fn succeeds (storing
      any returned message_id receipt) or reconcile_fn confirms receipt.
    - On definitive/known send failure, dedup for done-{tid} is cleared and the
      row returns to PENDING so the next retry tick recovers cleanly.
    - On ambiguous/uncertain acknowledgment (e.g. TimeoutError, ConnectionError),
      dedup is preserved and the row moves to PENDING_VERIFY (NO blind resend).
    - Missing/unsafe/corrupt required artifacts move the row to BLOCKED_ARTIFACT
      without calling send_fn or marking delivered=1.
    - Tasks absent from workspace()'s bounded recent list fall back to direct
      lookup methods (get_task/task/lookup_task) when provided by rt.
    - If format_notification returns None (dedup suppressed), the task is NOT
      marked delivered prematurely.
    """
    _validate_watcher_contract(watcher)
    watcher.expire_stale_leases(now_ts=now_ts)
    pending = watcher.list_pending()
    if not pending:
        return {
            "attempted": 0,
            "delivered": 0,
            "failed": 0,
            "skipped": 0,
            "blocked": 0,
            "pending_verify": 0,
            "reconciled": 0,
        }
    ws_cache = {}
    stats = {
        "attempted": 0,
        "delivered": 0,
        "failed": 0,
        "skipped": 0,
        "blocked": 0,
        "pending_verify": 0,
        "reconciled": 0,
    }
    for item in pending:
        proj = item["project_id"]
        tid = item["task_id"]
        dstate = str(item.get("delivery_state") or dc.DELIVERY_PENDING).upper()
        event_key = f"done-{tid}"
        formatted = False
        sent = False
        claimed = False
        lease_token = None
        idempotency_key = item.get("idempotency_key")
        payload_hash = item.get("payload_hash")
        try:
            # Handle uncertain outcomes & legacy unverified rows without blind resend
            if dstate == dc.DELIVERY_PENDING_VERIFY:
                if reconcile_fn is None:
                    stats["pending_verify"] += 1
                    stats["skipped"] += 1
                    continue
                try:
                    outcome = await _maybe_await(reconcile_fn, item)
                except Exception as exc:
                    print(f"watch_loop reconcile error task={tid}: {type(exc).__name__}: {exc}", flush=True)
                    stats["pending_verify"] += 1
                    stats["skipped"] += 1
                    continue
                # Prefer the persisted send_attempt_at timestamp so scans taken before
                # the actual send attempt cannot be accepted as authoritative absence.
                min_checked_at = item.get("send_attempt_at")
                if min_checked_at is None:
                    min_checked_at = item.get("created_at")
                if min_checked_at is None:
                    min_checked_at = item.get("updated_at")
                if min_checked_at is not None:
                    min_checked_at = float(min_checked_at)
                status, mid = _parse_reconcile_outcome(
                    outcome,
                    expected_channel_id=item.get("channel_id"),
                    expected_task_id=tid,
                    min_checked_at=min_checked_at,
                )
                if status == "found":
                    if mid and watcher.mark_delivered(
                        tid,
                        item.get("last_state") or "COMPLETED",
                        now_ts=now_ts,
                        message_id=mid,
                        verified_receipt=True,
                    ):
                        stats["reconciled"] += 1
                        stats["delivered"] += 1
                    else:
                        stats["pending_verify"] += 1
                        stats["skipped"] += 1
                elif status == "absent":
                    # Bind atomically to captured attempt_count & send_attempt_at (ABA fence).
                    # Fail closed (never fall back to unguarded reset) if adapter rejects fenced kwargs.
                    try:
                        reset_ok = watcher.mark_pending_retry(
                            tid,
                            reason="reconciled_absent",
                            now_ts=now_ts,
                            expected_state=dc.DELIVERY_PENDING_VERIFY,
                            expected_idempotency_key=item.get("idempotency_key"),
                            expected_attempt_count=item.get("attempt_count"),
                            expected_send_attempt_at=item.get("send_attempt_at"),
                        )
                    except TypeError:
                        reset_ok = False
                    if reset_ok:
                        comp.forget_notification(event_key)
                    stats["skipped"] += 1
                else:
                    stats["pending_verify"] += 1
                    stats["skipped"] += 1
                continue

            if dstate == dc.DELIVERY_IN_FLIGHT:
                stats["skipped"] += 1
                continue

            match, lookup_reason = await _lookup_task_with_reason(rt, proj, tid, ws_cache)
            if not match:
                watcher.mark_blocked_lookup(tid, reason=lookup_reason or "task_lookup_unavailable", now_ts=now_ts)
                stats["blocked"] += 1
                stats["skipped"] += 1
                continue
            state = str(match.get("state") or "UNKNOWN").upper()
            if state not in _TERMINAL_STATES:
                if state != item["last_state"]:
                    watcher.update_state(tid, state, now_ts=now_ts)
                stats["skipped"] += 1
                continue
            # Extract concise redacted finding + safe deliverable names
            res_obj = match.get("result") or {}
            if isinstance(res_obj, str):
                try:
                    res_obj = json.loads(res_obj)
                except Exception:
                    res_obj = {"finding": res_obj}
            full_finding = str(res_obj.get("finding") or match.get("reason") or "")
            summary_body, full_report_bytes = dc.prepare_report_summary_and_attachment(full_finding)
            raw_arts = list(res_obj.get("artifacts") or []) if isinstance(res_obj, dict) else []
            # A1 & A2: Always query registered task-bound deliverables so partial `result.artifacts`
            # cannot hide missing files, and NEVER treat a deliverables() HTTP error/503 as empty!
            if hasattr(rt, "deliverables"):
                try:
                    try:
                        delivs = await asyncio.to_thread(rt.deliverables, proj, task_id=tid)
                    except TypeError:
                        delivs = await asyncio.to_thread(rt.deliverables, proj)
                except Exception as exc:
                    print(f"watch_loop deliverables lookup error task={tid}: {type(exc).__name__}: {exc}", flush=True)
                    watcher.mark_blocked_lookup(tid, reason=f"deliverables_lookup_failed:{type(exc).__name__}", now_ts=now_ts)
                    stats["blocked"] += 1
                    stats["skipped"] += 1
                    continue
                if isinstance(delivs, list):
                    registered_for_task = [
                        d for d in delivs
                        if isinstance(d, dict) and str(d.get("task_id") or "").strip() == str(tid)
                    ]
                    raw_arts.extend(registered_for_task)
            # Compute current known artifact names before deciding whether to publish a generated report.
            art_names = [
                str(a.get("name") or "").strip() if isinstance(a, dict) else str(a).strip()
                for a in (raw_arts or [])
                if isinstance(a, (dict, str))
            ]
            art_names = list(dict.fromkeys(n for n in art_names if n))

            # P0-1, P0-2 & P1: Persist generated long-finding reports idempotently under a
            # collision-safe name that will actually be selected by latest-version delivery rules.
            auto_in_memory_file = None
            auto_chosen_name = None
            if full_report_bytes is not None:
                auto_sha = hashlib.sha256(full_report_bytes).hexdigest()
                # Determine the LATEST entry per filename across raw_arts (matching _resolve_artifacts).
                latest_by_name = {}
                for d in raw_arts:
                    if isinstance(d, dict):
                        nm = str(d.get("name") or "").strip()
                        if not nm:
                            continue
                        ver = d.get("version")
                        ver_i = int(ver) if isinstance(ver, int) or (isinstance(ver, str) and ver.isdigit()) else 0
                        prev = latest_by_name.get(nm)
                        if prev is None or ver_i >= prev[0]:
                            latest_by_name[nm] = (ver_i, d)
                    elif isinstance(d, str) and d.strip():
                        nm = d.strip()
                        latest_by_name.setdefault(nm, (0, None))

                candidate_names = ("report.md", "finding_report.md", f"finding_report_{auto_sha[:8]}.md")
                # Reuse ONLY if a candidate's LATEST version matches exact task, SHA, and is not missing.
                existing_auto = None
                for cname in candidate_names:
                    hit = latest_by_name.get(cname)
                    if hit is None or hit[1] is None:
                        continue
                    d = hit[1]
                    if (
                        str(d.get("task_id") or "").strip() == str(tid)
                        and str(d.get("sha256") or "").strip() == auto_sha
                        and not d.get("missing")
                    ):
                        existing_auto = d
                        break

                if existing_auto is not None:
                    # Already persisted as the latest version of its filename; reuse without republishing.
                    pass
                else:
                    # Choose the first candidate name not currently occupied by another latest artifact.
                    auto_name = next((c for c in candidate_names if c not in latest_by_name), f"finding_report_{auto_sha[:12]}.md")
                    auto_chosen_name = auto_name
                    if callable(getattr(rt, "register_deliverable_bytes", None)):
                        pub_entry = None
                        pub_exc = None
                        try:
                            pub_entry = await asyncio.to_thread(rt.register_deliverable_bytes, proj, tid, auto_name, full_report_bytes)
                        except Exception as exc:
                            pub_exc = exc
                            # ACK-loss safety: check whether publication actually committed with exact SHA.
                            if hasattr(rt, "deliverables"):
                                try:
                                    try:
                                        recheck = await asyncio.to_thread(rt.deliverables, proj, task_id=tid)
                                    except TypeError:
                                        recheck = await asyncio.to_thread(rt.deliverables, proj)
                                    if isinstance(recheck, list):
                                        for d in recheck:
                                            if (
                                                isinstance(d, dict)
                                                and str(d.get("task_id") or "").strip() == str(tid)
                                                and str(d.get("name") or "").strip() == auto_name
                                                and str(d.get("sha256") or "").strip() == auto_sha
                                                and not d.get("missing")
                                            ):
                                                pub_entry = d
                                                break
                                except Exception:
                                    pass
                        pub_ver = pub_entry.get("version") if isinstance(pub_entry, dict) else None
                        valid_pub = (
                            isinstance(pub_entry, dict)
                            and str(pub_entry.get("task_id") or "").strip() == str(tid)
                            and str(pub_entry.get("name") or "").strip() == auto_name
                            and str(pub_entry.get("sha256") or "").strip() == auto_sha
                            and isinstance(pub_ver, int)
                            and pub_ver >= 1
                        )
                        if not valid_pub:
                            reason = (
                                f"report_publish_failed:{type(pub_exc).__name__}"
                                if pub_exc is not None
                                else "report_publish_failed:invalid_or_mismatched_response"
                            )
                            print(f"watch_loop persist_report error task={tid}: {reason}", flush=True)
                            watcher.mark_blocked_lookup(tid, reason=reason, now_ts=now_ts)
                            stats["blocked"] += 1
                            stats["skipped"] += 1
                            continue
                        raw_arts.append(pub_entry)
                    else:
                        # Legacy runtime client without register_deliverable_bytes: attach in memory once.
                        auto_in_memory_file = file_factory(full_report_bytes, auto_name) if file_factory else (full_report_bytes, auto_name)
                        art_names.append(auto_name)

            art_names = [
                str(a.get("name") or "").strip() if isinstance(a, dict) else str(a).strip()
                for a in (raw_arts or [])
                if isinstance(a, (dict, str))
            ]
            if auto_in_memory_file is not None and auto_chosen_name:
                art_names.append(auto_chosen_name)
            art_names = list(dict.fromkeys(n for n in art_names if n))

            # Validate & fetch all declared artifacts (including persisted generated report)
            art_files, art_manifest, blocked_reason = await _resolve_artifacts(rt, proj, raw_arts, file_factory, task_id=tid)
            if blocked_reason is not None:
                watcher.mark_blocked_artifact(
                    tid,
                    reason=blocked_reason,
                    now_ts=now_ts,
                    artifact_manifest=art_manifest,
                )
                stats["blocked"] += 1
                stats["skipped"] += 1
                continue

            level = "completed" if state == "COMPLETED" else "blocker"
            zh = dc._is_zh(full_finding or match.get("prompt", ""))
            state_label = dc.friendly_state(state, zh=zh)
            summary = (
                (f"{state_label}。" if zh else f"{state_label}.")
                + (f"\n{summary_body}" if summary_body else "")
            )
            note = comp.format_notification(
                event_key=event_key,
                level=level,
                summary=summary,
                task_id=tid,
                artifacts=art_names,
                show_task_id=False,
            )
            if not note:
                # Never mark delivered when nothing was sent (e.g., dedup suppression).
                stats["skipped"] += 1
                continue
            formatted = True
            files = []
            if auto_in_memory_file is not None:
                files.append(auto_in_memory_file)
            files.extend(art_files)

            payload_hash = hashlib.sha256(
                f"{tid}|{state}|{note}|{json.dumps(art_manifest, sort_keys=True)}".encode("utf-8")
            ).hexdigest()
            idempotency_key = f"done:{tid}:{state}:{payload_hash[:16]}"
            # P0-3: ALWAYS append the reserved structured correlation footer regardless of prose.
            footer = f"\nref: `{idempotency_key}`"
            max_body = max(0, 2000 - len(footer))
            body = note if len(note) <= max_body else note[: max(0, max_body - 1)] + "…"
            outbound_note = f"{body}{footer}"
            lease_token = f"{lease_owner}:{secrets.token_hex(8)}"
            won = watcher.claim_for_delivery(
                tid,
                owner=lease_owner,
                lease_s=lease_s,
                idempotency_key=idempotency_key,
                payload_hash=payload_hash,
                artifact_manifest=art_manifest,
                now_ts=now_ts,
                lease_token=lease_token,
            )
            if not won:
                comp.forget_notification(event_key)
                stats["skipped"] += 1
                continue
            claimed = True

            stats["attempted"] += 1
            send_res = await send_fn(item["channel_id"], outbound_note, files)
            sent = True
            msg_id = _extract_message_id(send_res)
            if not msg_id:
                watcher.mark_pending_verify(
                    tid,
                    reason="missing_send_receipt",
                    now_ts=now_ts,
                    idempotency_key=idempotency_key,
                    payload_hash=payload_hash,
                    lease_token=lease_token,
                )
                stats["pending_verify"] += 1
            elif watcher.mark_delivered(
                tid,
                state,
                now_ts=now_ts,
                message_id=msg_id,
                lease_token=lease_token,
            ):
                stats["delivered"] += 1
            else:
                # Lease was fenced out (expired or superseded); leave state for reconciliation.
                stats["pending_verify"] += 1
        except Exception as exc:
            if _is_ambiguous_send_error(exc) and claimed and not sent:
                # Receiver may already have accepted this message: hold for reconciliation, do NOT clear dedup!
                # Advance send_attempt_at to completion time so post-claim / in-flight scans stay <= lower bound.
                if hasattr(watcher, "record_send_attempt"):
                    watcher.record_send_attempt(tid, now_ts=time.time() if now_ts is None else now_ts)
                watcher.mark_pending_verify(
                    tid,
                    reason=f"{type(exc).__name__}: {exc}",
                    now_ts=now_ts,
                    idempotency_key=idempotency_key,
                    payload_hash=payload_hash,
                    lease_token=lease_token,
                )
                stats["pending_verify"] += 1
            else:
                if claimed and not sent:
                    if watcher.mark_pending_retry(
                        tid,
                        reason=f"{type(exc).__name__}: {exc}",
                        now_ts=now_ts,
                        lease_token=lease_token,
                    ):
                        if formatted:
                            comp.forget_notification(event_key)
                    else:
                        # Lease expired/fenced out during send failure; do not clear dedup.
                        stats["pending_verify"] += 1
                elif formatted and not sent:
                    comp.forget_notification(event_key)
            stats["failed"] += 1
            print(f"watch_loop error task={tid}: {type(exc).__name__}: {exc}", flush=True)
    return stats


async def send_readiness_notice(base_url: str, db_path: Path):
    """Send one concise readiness notification once the live runtime connection is verified."""
    cfg = dt.load_auth_config()
    if not cfg.allowed_channel_ids or not cfg.owner_user_ids:
        return {"ok": False, "reason": "missing_config"}
    token = dt.read_bot_token()
    if not token:
        return {"ok": False, "reason": "bot_token_not_found"}
    rt = HttpRuntimeClient(base_url=base_url)
    ws = rt.workspace("system-inspection")
    task_count = len(ws.get("tasks", [])) if isinstance(ws, dict) else 0

    channel_id = int(next(iter(cfg.allowed_channel_ids)))
    store = dc.SQLiteApprovalStore(db_path)
    comp = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=store)
    note = comp.format_notification(
        event_key=f"ready-{int(time.time())}",
        level="milestone",
        summary=(
            f"DuoAI Discord Companion is live (connected to {base_url}/runtime19, "
            f"{task_count} system-inspection tasks visible). "
            "Try: `/status system-inspection` or ask for a read-only system check. "
            "Production DuoAI & Luna services remain unchanged."
        ),
    )

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    result = {}

    class NoticeClient(discord.Client):
        done = False

        async def on_ready(self):
            if self.done:
                return
            self.done = True
            try:
                ch = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
                sent = await ch.send(note, allowed_mentions=discord.AllowedMentions.none())
                result.update({"ok": True, "channel_id": str(ch.id), "message_id": str(sent.id), "tasks_visible": task_count})
            except Exception as exc:
                result.update({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
            finally:
                await self.close()

    async with NoticeClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await asyncio.wait_for(client.start(token, reconnect=False), timeout=30)
    return result


def make_discord_history_reconciler(fetch_channel_fn, *, scan_limit=100, min_settle_s=15.0, clock=None, expected_bot_id=None):
    """Build a read-only Discord channel-history reconciler emitting honest scan_provenance.

    Important Discord service semantics:
    - Positive match (`found`) IS authoritative when a matching bot message exists.
    - Absence (`not_found`) over Discord HTTP channel history is ONLY eventual
      consistency — a settle window and `< scan_limit` scan do NOT prove
      linearizable non-delivery, and default `show_task_id=False` messages may
      not carry `task_id`/`idempotency_key`. Therefore absence reports
      `consistency='eventual'` and `authoritative=False` so callers preserve
      uncertainty (`PENDING_VERIFY`) instead of blindly resending.
    """
    _clock = clock if clock is not None else time.time

    async def _reconcile(item):
        ch_id = str(item.get("channel_id") or "").strip()
        tid = str(item.get("task_id") or "").strip()
        idem = str(item.get("idempotency_key") or "").strip()
        if not ch_id or not tid:
            return {"found": False, "status": "inconclusive", "authoritative": False}
        now = float(_clock())
        # Use send_started_at for positive matching so messages accepted BEFORE a lost-ack
        # timeout are still reconciled as `found` without resending.
        attempt_ts = float(item.get("send_started_at") or item.get("send_attempt_at") or item.get("updated_at") or item.get("created_at") or 0)
        if attempt_ts <= 0 or (now - attempt_ts) < float(min_settle_s):
            return {"found": False, "status": "delayed_consistency", "authoritative": False}
        try:
            import datetime as _dt
            ch = await fetch_channel_fn(int(ch_id))
            # Scan slightly before attempt_ts to guard against minor clock skew
            after_dt = _dt.datetime.fromtimestamp(max(0.0, attempt_ts - 60.0), tz=_dt.timezone.utc)
            messages = []
            async for msg in ch.history(limit=int(scan_limit), after=after_dt, oldest_first=True):
                messages.append(msg)
                author = getattr(msg, "author", None)
                if not getattr(author, "bot", False):
                    continue
                if expected_bot_id is not None and str(getattr(author, "id", "") or "") != str(expected_bot_id):
                    continue
                msg_dt = getattr(msg, "created_at", None)
                if msg_dt is not None and hasattr(msg_dt, "timestamp"):
                    if float(msg_dt.timestamp()) < attempt_ts:
                        continue
                content = str(getattr(msg, "content", "") or "")
                # Require exact reserved structured footer token (never bare substring or prose echo).
                if idem:
                    import re as _re
                    if _re.search(rf"(?:^|\n)ref:\s*`{_re.escape(idem)}`\s*(?:$|\n)", content):
                        return {"found": True, "status": "found", "message_id": str(msg.id)}
            if len(messages) >= int(scan_limit):
                return {"found": False, "status": "incomplete_visibility", "authoritative": False, "incomplete": True}
            return {
                "found": False,
                "status": "inconclusive",
                "authoritative": False,
                "scan_provenance": {
                    "complete_scan": True,
                    "permission_ok": True,
                    "consistency": "eventual",
                    "scope": f"ch:{ch_id}/task:{tid}",
                    "checked_at": now,
                    "messages_scanned": len(messages),
                    "reason": "discord_history_eventual_consistency_no_guaranteed_correlation_marker",
                },
            }
        except Exception as exc:
            ename = type(exc).__name__.lower()
            if "forbidden" in ename or "permission" in ename or getattr(exc, "status", None) == 403:
                return {"found": False, "status": "permission_error", "authoritative": False, "permission_error": True}
            return {"found": False, "status": "error", "authoritative": False, "error": type(exc).__name__}

    return _reconcile


def _fetch_workspace_page(rt, pid, *, after_seq=None, limit=100):
    """Call rt.workspace with pagination when supported; fall back cleanly for older clients."""
    try:
        return rt.workspace(pid, after_seq=after_seq, limit=limit)
    except TypeError:
        return rt.workspace(pid)


def sync_web_tasks_to_watcher(watcher, rt, channel_id, *, project_ids=("system-inspection",), page_size=100):
    """Auto-register NEW Web-originated tasks into SQLiteWatchedTasks using monotonic task_seq.

    Outage-safe initialization:
      - NEVER marks `web_sync_initialized` when initial project discovery or any project's
        baseline high-water snapshot fails (preventing historical replay after recovery!).
      - Projects that failed initial baseline discovery are tracked in `web_sync_pending_init`
        so when they recover they snapshot `max_seq` (0 historical replay), distinct from
        genuinely NEW projects created after full baseline initialization (`cursor=0`).
    """
    added = 0
    seen_projects = list(project_ids)
    init_key = f"web_sync_initialized:{channel_id}"
    pending_key = f"web_sync_pending_init:{channel_id}"
    already_initialized = watcher.get_meta(init_key) is not None
    raw_pending = watcher.get_meta(pending_key)
    try:
        pending_init = set(json.loads(raw_pending)) if raw_pending else set()
    except Exception:
        pending_init = set()

    discovery_ok = False
    try:
        ws0 = _fetch_workspace_page(rt, seen_projects[0], limit=page_size)
        if isinstance(ws0, dict):
            discovery_ok = True
            for p in ws0.get("projects", []):
                pid = p.get("project_id") or p.get("id")
                if pid and pid not in seen_projects:
                    seen_projects.append(pid)
    except Exception:
        if not already_initialized:
            return 0

    any_baseline_failed = (not already_initialized) and (not discovery_ok)
    if not already_initialized and not discovery_ok:
        return 0

    for pid in seen_projects:
        cursor_key = f"web_sync_seq:{channel_id}:{pid}"
        raw_cursor = watcher.get_meta(cursor_key)
        if raw_cursor is None:
            if (not already_initialized) or (pid in pending_init):
                # Initial baseline (or recovery of a project that failed during initial baseline):
                # snapshot highest existing task_seq and register ZERO historical tasks.
                try:
                    ws_init = _fetch_workspace_page(rt, pid, limit=page_size)
                except Exception:
                    pending_init.add(pid)
                    any_baseline_failed = True
                    continue
                if not isinstance(ws_init, dict):
                    pending_init.add(pid)
                    any_baseline_failed = True
                    continue
                tasks_init = ws_init.get("tasks", [])
                max_seq = max((int(t.get("task_seq") or 0) for t in tasks_init if isinstance(t, dict)), default=0)
                watcher.set_meta(cursor_key, str(max_seq))
                pending_init.discard(pid)
                continue
            # Genuinely NEW project created AFTER full baseline initialization: start at 0
            watcher.set_meta(cursor_key, "0")
            raw_cursor = "0"

        cursor = int(raw_cursor)
        while True:
            try:
                ws = _fetch_workspace_page(rt, pid, after_seq=cursor, limit=page_size)
            except Exception:
                break
            batch = [t for t in (ws.get("tasks", []) if isinstance(ws, dict) else []) if isinstance(t, dict)]
            new_rows = [t for t in batch if t.get("task_seq") is not None and int(t["task_seq"]) > cursor]
            if not new_rows:
                break
            new_rows.sort(key=lambda r: int(r["task_seq"]))
            for t in new_rows:
                tid = t.get("task_id") or t.get("id")
                seq = int(t["task_seq"])
                if tid and watcher.get_task(tid) is None:
                    watcher.watch(tid, pid, channel_id, reply_message_id="")
                    added += 1
                if seq > cursor:
                    cursor = seq
            watcher.set_meta(cursor_key, str(cursor))
            if len(batch) < page_size:
                break

    watcher.set_meta(pending_key, json.dumps(sorted(pending_init)))
    if not already_initialized and discovery_ok and not any_baseline_failed:
        watcher.set_meta(init_key, "1")
    return added


def prepare_direct_reply_attachments(res):
    """Validate and extract direct SHA-256-verified attachment blobs from handle_message() response."""
    items = []
    failed = []
    if not (isinstance(res, dict) and res.get("ok") and res.get("deliver_attachments")):
        return items, failed
    for att in (res.get("attachments") or []):
        if not isinstance(att, dict):
            continue
        fname = str(att.get("filename") or "").strip()
        blob = att.get("bytes")
        exp_sha = str(att.get("sha256") or "").strip().lower()
        if not fname or not isinstance(blob, (bytes, bytearray)) or not blob:
            failed.append(fname or "<unnamed>")
            continue
        b = bytes(blob)
        if exp_sha and hashlib.sha256(b).hexdigest() != exp_sha:
            failed.append(fname)
            continue
        items.append((fname, b))
    return items, failed


async def run_listener(base_url: str, db_path: Path):
    """Run the bidirectional Discord Companion listener wired to the live DuoAI HTTP API."""
    cfg = dt.load_auth_config()
    token = dt.read_bot_token()
    if not token:
        raise SystemExit("bot token not found")
    rt = HttpRuntimeClient(base_url=base_url)
    store = dc.SQLiteApprovalStore(db_path)
    dedup = dc.SQLiteMessageDedup(db_path)
    watcher = dc.SQLiteWatchedTasks(db_path)
    try:
        import semantic_router as sr
        classifier = sr.make_provider_classifier(("agy", "codex"), timeout_s=30)
    except Exception:
        classifier = None
    comp = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=store, classifier=classifier, watched_tasks=watcher)
    primary_channel_id = next(iter(sorted(cfg.allowed_channel_ids)), None)

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    intents.messages = True
    intents.message_content = True

    class CompanionClient(discord.Client):
        _watch_task = None

        async def _deliver_loop(self):
            await self.wait_until_ready()
            while not self.is_closed():
                try:
                    if primary_channel_id:
                        await asyncio.to_thread(sync_web_tasks_to_watcher, watcher, rt, primary_channel_id)

                    async def _send(channel_id, note, files):
                        ch = self.get_channel(int(channel_id)) or await self.fetch_channel(int(channel_id))
                        sent_msg = await ch.send(note, files=files, allowed_mentions=discord.AllowedMentions.none())
                        return getattr(sent_msg, "id", None)

                    async def _fetch_ch(cid):
                        return self.get_channel(int(cid)) or await self.fetch_channel(int(cid))

                    _reconciler = make_discord_history_reconciler(
                        _fetch_ch,
                        scan_limit=100,
                        min_settle_s=15.0,
                        expected_bot_id=getattr(self.user, "id", None),
                    )
                    await process_pending_deliveries(
                        watcher=watcher,
                        rt=rt,
                        comp=comp,
                        send_fn=_send,
                        reconcile_fn=_reconciler,
                        file_factory=lambda blob, name: discord.File(io.BytesIO(blob), filename=name),
                    )
                except Exception as exc:
                    print(f"watch_loop error: {type(exc).__name__}: {exc}", flush=True)
                await asyncio.sleep(15)

        async def on_ready(self):
            print(
                f"DuoAI DiscordCompanion READY base_url={base_url} channels={sorted(cfg.allowed_channel_ids)}",
                flush=True,
            )
            if self._watch_task is None or self._watch_task.done():
                self._watch_task = asyncio.create_task(self._deliver_loop())

        async def on_message(self, message):
            if message.author.bot:
                return
            is_dm = isinstance(message.channel, discord.DMChannel)
            ok, _ = comp.authorize_event(
                user_id=message.author.id,
                channel_id=message.channel.id,
                is_dm=is_dm,
            )
            if not ok:
                return
            if not dedup.claim(message.id):
                return  # restart-safe duplicate suppression
            ref_msg_id = getattr(getattr(message, "reference", None), "message_id", None)
            res = await asyncio.to_thread(
                comp.handle_message,
                user_id=message.author.id,
                channel_id=message.channel.id,
                text=message.content,
                is_dm=is_dm,
                request_id=f"discord-{message.id}",
                reply_to_message_id=ref_msg_id,
            )
            if res.get("ok") and res.get("action") == "submit" and res.get("task_id"):
                tid = res["task_id"]
                pid = res.get("project_id", "system-inspection")
                watcher.watch(tid, pid, message.channel.id, message.id)
                watcher.record_message_task(message.id, tid, pid)
            reply_files = []
            reply_text = res["reply"]
            if res.get("ok") and res.get("deliver_attachments") and res.get("attachments"):
                direct_items, failed_files = prepare_direct_reply_attachments(res)
                for fname, blob in direct_items:
                    reply_files.append(discord.File(io.BytesIO(blob), filename=fname))
                if failed_files:
                    reply_text += "\n(注意：無法附上部分檔案：" + ", ".join(failed_files) + ")"
            elif res.get("ok") and res.get("deliver_attachments") and res.get("artifacts"):
                pid = res.get("project_id", "system-inspection")
                tid_ctx = res.get("task_id")
                meta_by_name = {
                    str(m.get("name")): m
                    for m in (res.get("artifact_meta") or [])
                    if isinstance(m, dict) and m.get("name")
                }
                failed_files = []
                for fname in res["artifacts"]:
                    meta = meta_by_name.get(str(fname), {})
                    try:
                        if hasattr(rt, "fetch_artifact_bytes"):
                            blob = await asyncio.to_thread(
                                rt.fetch_artifact_bytes,
                                pid,
                                fname,
                                task_id=meta.get("task_id") or tid_ctx,
                                version=meta.get("version"),
                                expected_sha256=meta.get("expected_sha256") or meta.get("sha256"),
                            )
                        else:
                            blob = await asyncio.to_thread(rt.artifact, pid, fname)
                        if isinstance(blob, (bytes, bytearray)) and blob:
                            reply_files.append(discord.File(io.BytesIO(bytes(blob)), filename=str(fname)))
                        else:
                            failed_files.append(str(fname))
                    except Exception as exc:
                        print(f"attachment_fetch_error project={pid} task={tid_ctx} file={fname}: {type(exc).__name__}: {exc}", flush=True)
                        failed_files.append(str(fname))
                if failed_files:
                    reply_text += "\n(注意：無法附上部分檔案：" + ", ".join(failed_files) + ")"
            sent = await message.reply(reply_text, files=reply_files, allowed_mentions=discord.AllowedMentions.none())
            if res.get("ok") and res.get("task_id") and getattr(sent, "id", None):
                watcher.record_message_task(sent.id, res["task_id"], res.get("project_id", "system-inspection"))

    async with CompanionClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await client.start(token)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:18747")
    ap.add_argument("--db", default=str(Path.home() / ".duo-research" / "discord_companion_state.sqlite"))
    ap.add_argument("--send-ready", action="store_true")
    ap.add_argument("--listen", action="store_true")
    args = ap.parse_args()
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if args.send_ready:
        print(json.dumps(asyncio.run(send_readiness_notice(args.base_url, db_path)), indent=2, ensure_ascii=False))
    elif args.listen:
        asyncio.run(run_listener(args.base_url, db_path))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
