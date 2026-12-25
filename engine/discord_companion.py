"""Secure bidirectional Discord Companion adapter wired to canonical runtime19/dispatch17/execution_policy.

Design invariants:
- Fail-closed owner identity allowlist AND private channel allowlist (DMs disabled unless allow_dm=True).
- Zero arbitrary shell execution: natural-language submissions go through execution_policy.route_instruction()
  and runtime19.submit() with exact contract compliance and deterministic authorization enforcement.
- Thread-safe, scoped, expiring, single-use HMAC-SHA256 approval tokens bound to
  (action, task_id, candidate_sha, scope, expires_at, nonce).
- Anti-spam notification deduplication, rate limiting, secret redaction, and mention neutralization.
- Safe deliverable filtering reusing runtime19._safe_deliverable_name().
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import secrets
import threading
import time

import execution_policy
import runtime19

# Strict command grammar (never passes raw shell commands to subprocess)
_CMD_STATUS = re.compile(r"^/status(?:\s+([a-zA-Z0-9._-]+))?(?:\s+([a-fA-F0-9]{8,64}))?$")
_CMD_CONTROL = re.compile(r"^/(pause|resume|cancel)\s+([a-zA-Z0-9._-]+)\s+([a-fA-F0-9]{8,64})$")
_CMD_APPROVE = re.compile(r"^/approve\s+([A-Za-z0-9._:-]+)$")
_CMD_TASK = re.compile(r"^/task\s+([a-zA-Z0-9._-]+)\s+(.+)$", re.S)
_SENSITIVE_ACTIONS = frozenset({"deploy_production", "privilege_expansion", "destructive_op", "new_spending"})
_SECRET_REDACT = re.compile(
    r"(?i)(?:sk-[a-z0-9]{12,}|ghp_[a-z0-9]{20,}|(?:token|secret|password|api[_-]?key)\s*[:=]\s*[^\s,;]+)"
)
_REQUIRED_APR_KEYS = frozenset({"expected_action", "expected_task_id", "expected_sha", "expected_scope"})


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
    """Thread-safe secure command router & approval verifier for DuoAI's Discord Companion."""

    def __init__(self, config: DiscordAuthConfig, *, runtime_mod=None, clock=None):
        self.config = config
        self.rt = runtime_mod if runtime_mod is not None else runtime19
        self._clock = clock if clock is not None else time.time
        self._lock = threading.Lock()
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
        with self._lock:
            self._issued_approvals[token_id] = {"payload": payload, "mac": mac}
        return token_id, dict(payload)

    def _sign(self, payload):
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hmac.new(self.config.approval_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    def verify_and_consume_approval(self, token_id, *, expected_action, expected_task_id, expected_sha, expected_scope):
        """Thread-safe single-use verification bound to exact action, task_id, candidate_sha, scope, and expiration."""
        with self._lock:
            rec = self._issued_approvals.get(token_id)
            if not rec:
                return False, "unknown_approval_token"
            payload = rec["payload"]
            if not hmac.compare_digest(rec["mac"], self._sign(payload)):
                return False, "invalid_signature"
            if payload["nonce"] in self._used_nonces:
                return False, "approval_already_consumed"
            if int(self._clock()) >= int(payload["expires_at"]):
                return False, "approval_expired"
            if payload["action"] != expected_action:
                return False, "action_mismatch"
            if payload["task_id"] != expected_task_id:
                return False, "task_id_mismatch"
            if payload["candidate_sha"] != expected_sha:
                return False, "candidate_sha_mismatch"
            if payload["scope"] != expected_scope:
                return False, "scope_mismatch"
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
                # Expose minimal non-sensitive fields only (full task_id so /cancel can copy it directly)
                safe_tasks = [
                    {"task_id": t.get("task_id", ""), "state": t.get("state", "UNKNOWN")}
                    for t in tasks[:5]
                ]
                summary = [f"{t['task_id']}: {t['state']}" for t in safe_tasks]
                return {"ok": True, "action": "status", "project_id": project_id, "tasks": safe_tasks, "reply": "\n".join(summary) or "No tasks found."}
            except Exception:
                return {"ok": False, "error": "status_unavailable", "reply": "Status unavailable."}

        # 4. Natural-language task submission: /task <project_id> <instruction> OR plain text
        m_task = _CMD_TASK.match(msg)
        if m_task:
            project_id, instruction = m_task.group(1), m_task.group(2).strip()
        else:
            project_id, instruction = self.config.default_project_id, msg

        is_sys = project_id == execution_policy.SYSTEM_INSPECTION_SCOPE
        authorized_policies = ("RESEARCH",) if is_sys else ("RESEARCH", "EXECUTION")
        decision = execution_policy.route_instruction(instruction, authorized_policies=authorized_policies)
        req_id = request_id or f"discord-{secrets.token_hex(6)}"

        # Projectless system-inspection scope requires RESEARCH + explicit allow_readonly_tools=True.
        # runtime19.submit() requires project_id=None when system_inspection=True.
        if is_sys:
            if decision["execution_policy"] != "RESEARCH" or not decision["allow_readonly_tools"]:
                return {
                    "ok": False,
                    "error": "readonly_inspection_required",
                    "reply": "Projectless system-inspection scope only accepts authorized read-only inspection requests.",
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
            return {
                "ok": True,
                "action": "submit",
                "project_id": project_id,
                "task_id": task_id,
                "allow_readonly_tools": bool(decision["allow_readonly_tools"]),
                "reply": f"Accepted {project_id}/{task_id}.",
            }
        except Exception:
            return {"ok": False, "error": "submit_rejected", "reply": "Task rejected by runtime policy."}

    def format_notification(self, *, event_key, level, summary, task_id=None, artifacts=()):
        """Rate-limited, deduplicated, redacted notification formatter (neutralizes @mentions)."""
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
        prefix = {"milestone": "[Milestone]", "completed": "[Completed]", "blocker": "[Blocker]", "approval": "[Approval Required]"}.get(level, "[Info]")
        lines = [f"{prefix} {safe_summary}"]
        if task_id:
            lines.append(f"Task: `{str(task_id)}`")
        if safe_artifacts:
            lines.append("Artifacts: " + ", ".join(safe_artifacts))
        return "\n".join(lines)
