"""Authorized, persistent dispatch of text-only research analysis in fresh CLI sessions."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import uuid

import agent_protocol19
import orchestrator16 as orch
import research17 as store
import research117
import studio

AGENTS = {"codex": "o", "agy": "g", "claude": "c"}


def executable(agent):
    return "agy" if agent == "claude" else agent

TRIGGERS = {"experiment_completed", "anomaly", "stagnation", "new_strategy"}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"finding": {"type": "string"}, "next_step": {"type": "string"}},
    "required": ["finding", "next_step"],
}
TABLE = """CREATE TABLE IF NOT EXISTS dispatch17 (
    project_id TEXT NOT NULL, task_id TEXT NOT NULL, agent_id TEXT, session_id TEXT,
    prompt TEXT NOT NULL, priority INTEGER NOT NULL, owner TEXT NOT NULL,
    resource_budget TEXT NOT NULL, approval_state TEXT NOT NULL, expected_artifacts TEXT NOT NULL,
    timeout INTEGER NOT NULL, retry_limit INTEGER NOT NULL, idempotency_key TEXT NOT NULL,
    state TEXT NOT NULL, round INTEGER NOT NULL, context TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    run_token TEXT, expires REAL, retry_at REAL NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '',
    result TEXT, exit_code INTEGER, PRIMARY KEY(project_id,task_id), UNIQUE(project_id,idempotency_key)
)"""
ACTIVE = ("DISPATCHED", "RUNNING")


def init(db):
    orch.init(db)
    db.execute(TABLE)
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS dispatch17_agent_busy ON dispatch17(agent_id)
                  WHERE state IN ('DISPATCHED','RUNNING')""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS dispatch17_project_busy ON dispatch17(project_id)
                  WHERE state IN ('DISPATCHED','RUNNING')""")


def scope(db, project):
    if project == "system-inspection":
        row = {"goal": "Authorized read-only system inspection", "target_value": 1,
               "metric_key": "quality", "metric_op": ">=", "config": json.dumps({"runtime19": {"skills": ["structured-analysis"], "authorized_policies": ["RESEARCH"]}})}
        policy = {"mode": "AUTONOMOUS", "agents": ["codex", "agy"], "max_rounds": 1,
                  "max_tasks": 100, "seconds": 300, "retry_limit": 2}
        return row, policy
    if not store.managed(db, project, time.time()):
        raise ValueError("dispatch requires a Duo-managed project")
    row = db.execute("SELECT goal,target_value,metric_key,metric_op,config FROM orch_projects WHERE id=?", (project,)).fetchone()
    policy = json.loads(row["config"]).get("dispatch17")
    if not isinstance(policy, dict) or policy.get("mode") not in {"MANUAL", "SUPERVISED", "AUTONOMOUS"}:
        raise ValueError("configure a dispatch scope in the project first")
    agents = policy.get("agents")
    if not isinstance(agents, list) or not agents or any(agent not in AGENTS for agent in agents):
        raise ValueError("invalid dispatch agent allowlist")
    for key, lower, upper in (("max_rounds", 1, 10), ("max_tasks", 1, 100),
                              ("seconds", 1, 300), ("retry_limit", 0, 3)):
        if type(policy.get(key)) is not int or not lower <= policy[key] <= upper:
            raise ValueError(f"invalid dispatch policy limit {key}")
    return row, policy


def insert(db, project, key, prompt, context, round_number, priority, policy):
    existing = db.execute("SELECT task_id FROM dispatch17 WHERE project_id=? AND idempotency_key=?", (project, key)).fetchone()
    if existing:
        return existing["task_id"]
    count = db.execute("SELECT count(*) FROM dispatch17 WHERE project_id=?", (project,)).fetchone()[0]
    if count >= policy["max_tasks"] or round_number > policy["max_rounds"]:
        return None
    task = uuid.uuid4().hex
    approval = {"MANUAL": "MANUAL", "SUPERVISED": "PENDING", "AUTONOMOUS": "SCOPED"}[policy["mode"]]
    db.execute(
        """INSERT INTO dispatch17(project_id,task_id,prompt,priority,owner,resource_budget,approval_state,
           expected_artifacts,timeout,retry_limit,idempotency_key,state,round,context)
           VALUES(?,?,?,?,'duo',?,?,?,?,?,?,?,?,?)""",
        (project, task, prompt, priority, json.dumps({"gpu": 0, "tools": [], "agents": policy["agents"]}), approval,
         '["structured_result"]', policy["seconds"], policy["retry_limit"], key,
         "QUEUED" if approval == "SCOPED" else "BLOCKED_APPROVAL", round_number, json.dumps(context, allow_nan=False)),
    )
    store.event(db, "plan", dict(round=round_number, approval=approval), project, task)
    return task


def observe(project, trigger, evidence, *, model=None, checkpoint=None, seconds_remaining=None, priority=50):
    if trigger not in TRIGGERS or not isinstance(evidence, dict) or not evidence:
        raise ValueError("research wake requires a qualifying trigger and evidence")
    if seconds_remaining is not None and (type(seconds_remaining) is not int or seconds_remaining < 0):
        raise ValueError("invalid remaining time")
    if type(priority) is not int:
        raise ValueError("invalid priority")
    if len(json.dumps(evidence, allow_nan=False)) > 8000:
        raise ValueError("evidence exceeds context budget")
    with store.transaction() as db:
        init(db)
        row, policy = scope(db, project)
        hypotheses = db.execute(
            "SELECT statement,stage,status,evidence_summary FROM orch_hypotheses WHERE project_id=? ORDER BY updated DESC LIMIT 8", (project,)
        ).fetchall()
        context = {
            "goal": row["goal"], "criteria": [row["metric_key"], row["metric_op"], row["target_value"]],
            "evidence": evidence, "hypotheses": [dict(item) for item in hypotheses],
            "model": model, "checkpoint": checkpoint, "seconds_remaining": seconds_remaining,
            "deadline": time.time() + seconds_remaining if seconds_remaining is not None else None,
        }
        if len(json.dumps(context, allow_nan=False)) > 12000:
            raise ValueError("research context exceeds budget")
        key = research117.fingerprint([trigger, evidence, model, checkpoint])
        store.event(db, "observe", {"trigger": trigger}, project, identity=key)
        store.event(db, "analyze", {"trigger": trigger, "action": "review evidence"}, project, identity=key)
        return insert(db, project, key, "Analyze the verified evidence and propose one testable next step.", context, 1, priority, policy)


def approve(project, task):
    with store.transaction() as db:
        init(db)
        _, policy = scope(db, project)
        if policy["mode"] != "SUPERVISED":
            raise ValueError("only supervised tasks accept approval")
        updated = db.execute(
            """UPDATE dispatch17 SET state='QUEUED',approval_state='APPROVED',reason=''
               WHERE project_id=? AND task_id=? AND state='BLOCKED_APPROVAL' AND approval_state='PENDING'""",
            (project, task),
        )
        if updated.rowcount != 1:
            raise ValueError("task is not awaiting approval")
        store.event(db, "approval", {}, project, task)


def cancel(project, task):
    with store.transaction() as db:
        init(db)
        updated = db.execute(
            """UPDATE dispatch17 SET state='CANCELLED'
               WHERE project_id=? AND task_id=? AND state IN ('QUEUED','BLOCKED_APPROVAL')""",
            (project, task),
        )
        if not updated.rowcount:
            raise ValueError("only waiting tasks can be cancelled")
        store.event(db, "cancelled", {}, project, task)


def _read_proc_starttime(pid):
    """Read Linux /proc/<pid>/stat start_time (field 22) to defeat PID reuse.

    Returns int start_time_ticks if process exists, None if definitively gone,
    or 'UNKNOWN' if unreadable/non-Linux (callers MUST fail closed on 'UNKNOWN').
    """
    try:
        pid_int = int(pid)
        if pid_int <= 0:
            return "UNKNOWN"
    except (TypeError, ValueError):
        return "UNKNOWN"
    stat_path = Path(f"/proc/{pid_int}/stat")
    try:
        raw = stat_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        return "UNKNOWN"
    # Field 2 (comm) may contain spaces/parens; split on the last ')'
    rp = raw.rfind(")")
    if rp == -1:
        return "UNKNOWN"
    rest = raw[rp + 2:].split()
    if len(rest) < 20:
        return "UNKNOWN"
    try:
        return int(rest[19])
    except ValueError:
        return "UNKNOWN"


def _read_boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _pgid_has_survivors(pgid):
    """Return True if any process remains in pgid, False if gone, None if uncertain."""
    try:
        pg = int(pgid)
        if pg <= 0:
            return None
        os.killpg(pg, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None


def capture_worker_identity(pid, *, pgid=None):
    """Capture tamper-evident (host, boot_id, pid, pgid, start_time_ticks) for a local worker."""
    st = _read_proc_starttime(pid)
    if not isinstance(st, int):
        return None
    import socket
    rec_pgid = pgid
    if rec_pgid is None and hasattr(os, "getpgid"):
        try:
            rec_pgid = os.getpgid(int(pid))
        except OSError:
            rec_pgid = None
    return {
        "host": socket.gethostname(),
        "boot_id": _read_boot_id(),
        "pid": int(pid),
        "pgid": int(rec_pgid) if isinstance(rec_pgid, int) and rec_pgid > 0 else None,
        "start_time_ticks": st,
    }


def verify_local_worker_exited(stale_row, now=None):
    """Trusted OS-level fence verifier checking host, boot_id, PID+start_time, AND process group.

    Defeats PID reuse via /proc/<pid>/stat start_time_ticks, detects host reboots
    via boot_id, refuses to guess across different hosts, and checks pgid so
    surviving descendant processes block unsafe replay (fail-closed).
    """
    try:
        raw_ctx = stale_row["context"]
        ctx = json.loads(raw_ctx) if raw_ctx else {}
    except Exception:
        return False
    wi = ctx.get("worker_identity") if isinstance(ctx, dict) else None
    if not isinstance(wi, dict):
        return False
    import socket
    rec_host = wi.get("host")
    if rec_host is not None and str(rec_host) != socket.gethostname():
        return False
    rec_boot = wi.get("boot_id")
    cur_boot = _read_boot_id()
    if rec_boot and cur_boot and str(rec_boot) != str(cur_boot):
        return True  # Host definitively rebooted; prior-boot worker processes cannot survive.
    pid = wi.get("pid")
    expected_st = wi.get("start_time_ticks")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if isinstance(expected_st, bool) or not isinstance(expected_st, int):
        return False
    current_st = _read_proc_starttime(pid)
    if current_st == "UNKNOWN":
        return False
    if current_st is not None and current_st == expected_st:
        return False  # Original worker process is still alive.
    # Parent is gone (or PID reused); verify no descendant survives in its process group.
    rec_pgid = wi.get("pgid")
    if rec_pgid is not None:
        # Only check pgid if distinct from controller's own process group
        if hasattr(os, "getpgrp") and int(rec_pgid) != os.getpgrp():
            surv = _pgid_has_survivors(rec_pgid)
            if surv is not False:
                return False
    return True


def _reap_expired_leases(db, now, *, fence_verifier=None):
    """Deterministically reap expired DISPATCHED/RUNNING leases (zero model calls required).

    Trust boundary: External task `context["recovery"]` JSON can NEVER assert
    fencing, worker termination, or execution ownership. Automatic recovery is
    permitted ONLY when a trusted runtime `fence_verifier(stale_row, now) -> bool`
    explicitly returns True (with non-empty `run_token`). Otherwise expired
    leases fail closed to FAILED ('dispatch outcome unknown after timeout').
    """
    expired = db.execute(
        "SELECT * FROM dispatch17 WHERE state IN ('DISPATCHED','RUNNING') AND expires<?",
        (now,),
    ).fetchall()
    reaped = 0
    for stale in expired:
        try:
            stale_ctx = json.loads(stale["context"]) if stale["context"] else {}
        except Exception:
            stale_ctx = {}
        rec_cfg = stale_ctx.get("recovery") if isinstance(stale_ctx, dict) else None
        has_rec_cfg = isinstance(rec_cfg, dict)
        ckpt_path = (
            stale_ctx.get("checkpoint_path")
            if isinstance(stale_ctx, dict) and stale_ctx.get("checkpoint_path")
            else (rec_cfg.get("checkpoint_path") if has_rec_cfg else None)
        )
        authoritative_ok = False
        if callable(fence_verifier) and stale["run_token"] and str(stale["run_token"]).strip():
            try:
                authoritative_ok = fence_verifier(stale, now) is True
            except Exception:
                authoritative_ok = False
        if (ckpt_path or has_rec_cfg) and authoritative_ok:
            cfg = rec_cfg if has_rec_cfg else {}
            explicitly_idempotent = cfg.get("idempotent") is True
            try:
                recover_task(
                    db,
                    stale,
                    failure_kind=cfg.get("failure_kind", "crash"),
                    checkpoint_path=ckpt_path,
                    input_version=cfg.get("input_version", "v1"),
                    idempotent=explicitly_idempotent,
                    host_available=bool(cfg.get("host_available", True)),
                    alt_host_ready=bool(cfg.get("alt_host_ready", False)),
                    fenced=True,
                    now=now,
                )
            except Exception as exc:
                db.execute(
                    """UPDATE dispatch17 SET state='FAILED',reason=?
                       WHERE project_id=? AND task_id=? AND state IN ('DISPATCHED','RUNNING') AND run_token IS ?""",
                    (f"recovery error: {type(exc).__name__}", stale["project_id"], stale["task_id"], stale["run_token"]),
                )
        else:
            db.execute(
                """UPDATE dispatch17 SET state='FAILED',reason='dispatch outcome unknown after timeout'
                   WHERE project_id=? AND task_id=? AND state IN ('DISPATCHED','RUNNING') AND run_token IS ?""",
                (stale["project_id"], stale["task_id"], stale["run_token"]),
            )
        reaped += 1
    return reaped


_DEFAULT_FENCE_VERIFIER = object()


def reap_expired_leases(*, fence_verifier=_DEFAULT_FENCE_VERIFIER):
    """Public deterministic maintenance helper: reap expired leases with zero model calls."""
    _fv = verify_local_worker_exited if fence_verifier is _DEFAULT_FENCE_VERIFIER else fence_verifier
    with store.transaction() as db:
        init(db)
        return _reap_expired_leases(db, time.time(), fence_verifier=_fv)


def _take(available, project_filter=None, quota_status=None, *, fence_verifier=_DEFAULT_FENCE_VERIFIER):
    """Claim one eligible queued task after deterministically reaping expired leases."""
    _fv = verify_local_worker_exited if fence_verifier is _DEFAULT_FENCE_VERIFIER else fence_verifier
    now = time.time()
    with store.transaction() as db:
        init(db)
        _reap_expired_leases(db, now, fence_verifier=_fv)
        active = db.execute("SELECT project_id,agent_id FROM dispatch17 WHERE state IN ('DISPATCHED','RUNNING')").fetchall()
        busy_agents = {row["agent_id"] for row in active}
        busy_projects = {row["project_id"] for row in active}
        rows = db.execute("SELECT * FROM dispatch17 WHERE state='QUEUED' AND retry_at<=? ORDER BY priority DESC,rowid", (now,)).fetchall()
        for row in rows:
            project, task = row["project_id"], row["task_id"]
            if project_filter is not None and project != project_filter:
                continue
            if project in busy_projects:
                db.execute("UPDATE dispatch17 SET reason='another turn is active for this project' WHERE project_id=? AND task_id=?",
                           (project, task))
                continue
            try:
                _, policy = scope(db, project)
                authorized = {"SUPERVISED": "APPROVED", "AUTONOMOUS": "SCOPED"}.get(policy["mode"]) == row["approval_state"]
            except ValueError:
                authorized = False
            if not authorized:
                db.execute("UPDATE dispatch17 SET state='BLOCKED_APPROVAL',approval_state='PENDING',reason='project scope changed' WHERE project_id=? AND task_id=?", (project, task))
                continue
            context = json.loads(row["context"])
            if context.get("peer181"):
                peer = db.execute("SELECT state,data FROM peer181 WHERE project=?", (project,)).fetchone()
                if not peer or peer["state"] not in {"DISPATCHING", "WAITING_AGENT", "QUOTA_PAUSED"}:
                    continue
                owner = json.loads(peer["data"])
                if (owner["paused"] or owner.get("task") != task
                        or peer["state"] == "QUOTA_PAUSED" and owner.get("quota_source") != "agent"):
                    continue
            tool = context.get("tool191")
            if tool:
                from tool_runtime191 import authorize
                try:
                    authorize(db, project, tool["id"], tool["args"])
                except ValueError:
                    db.execute("UPDATE dispatch17 SET state='FAILED',reason='tool authority changed' WHERE task_id=?", (task,))
                    continue
            remaining = context["deadline"] - now if context["deadline"] is not None else row["timeout"]
            if remaining < 1 or row["round"] > policy["max_rounds"] or row["attempts"] >= min(row["retry_limit"],policy["retry_limit"]) + 1:
                db.execute("UPDATE dispatch17 SET state='FAILED',reason='dispatch budget expired' WHERE project_id=? AND task_id=?", (project, task))
                continue
            budget = json.loads(row["resource_budget"])
            previous_agent = row["agent_id"] if row["attempts"] else (context.get("previous_round") or {}).get("agent")
            protocol = context.get("runtime19")
            if protocol and not previous_agent:
                previous_agent = protocol.get("previous_agent")
            eligible = [agent for agent in agent_protocol19.candidates(policy["agents"], protocol, previous=previous_agent)
                        if agent in budget["agents"]]
            if tool:
                eligible = ["tool"]
            agent = next((agent for agent in eligible if available.get(agent) and agent not in busy_agents), None)
            if not agent:
                reason = (agent_protocol19.distinguish_quota(available, eligible, busy_agents, quota_status)
                          if protocol else "agent busy, unavailable, or quota exhausted")
                db.execute("UPDATE dispatch17 SET reason=? WHERE project_id=? AND task_id=?", (reason, project, task))
                continue
            token = uuid.uuid4().hex
            timeout = int(min(row["timeout"], policy["seconds"], remaining))
            db.execute(
                """UPDATE dispatch17 SET state='DISPATCHED',agent_id=?,run_token=?,expires=?,attempts=attempts+1,reason=''
                   WHERE project_id=? AND task_id=?""", (agent, token, now + timeout + 30, project, task))
            route = {"agent": agent}
            if protocol:
                route.update(role=protocol["role"], skill=protocol["skill"], eligible=eligible,
                             previous_agent=previous_agent)
                for key in ("requested_agent", "requested_model", "requested_effort", "execution_mode"):
                    if protocol.get(key):
                        route[key] = protocol[key]
            store.event(db, "dispatch", route, project, task, identity=token)
            return dict(row) | {"agent_id": agent, "run_token": token, "timeout": timeout}
    return None


def execute_cli(row, *, response_schema=SCHEMA):
    agent = row["agent_id"]
    if agent not in AGENTS:
        raise ValueError("invalid agent")
    if os.name != "posix":
        return _execute_cli(row, response_schema=response_schema)
    import fcntl
    lease_root = studio.ROOT / "cli-leases"
    lease_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (lease_root / executable(agent)).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None, None, "agent busy", None
        return _execute_cli(row, response_schema=response_schema, lease_fd=lock.fileno())


def _checkpoint_input_identity(project_id, task_id, prompt):
    import hashlib as _hashlib
    return _hashlib.sha256(f"{project_id}|{task_id}|{prompt}".encode("utf-8")).hexdigest()


def _task_checkpoint_dir(project_id, task_id):
    """Return the authorized task-specific checkpoint directory (traversal-safe)."""
    pid = str(project_id or "").strip()
    tid = str(task_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", pid) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", tid):
        raise ValueError("invalid project or task identifier for checkpoint scope")
    ws_root = (studio.ROOT / "workspaces").resolve()
    target = (ws_root / pid / "checkpoints" / tid).resolve()
    if not target.is_relative_to(ws_root):
        raise ValueError("checkpoint directory escapes workspace root")
    return target


def _flush_cli_checkpoint_file(project_id, task_id, run_token, ckpt_dir):
    """Read `<ckpt_dir>/progress.json` written by a live CLI worker and persist fenced progress."""
    if not run_token or not ckpt_dir:
        return None
    pf = Path(ckpt_dir) / "progress.json"
    if not pf.is_file() or pf.is_symlink():
        return None
    try:
        if pf.stat().st_size > 65536:
            return None
        data = json.loads(pf.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        raw_arts = data.get("intermediate_artifacts") or []
        art_paths = []
        for a in raw_arts:
            if isinstance(a, str) and a.strip():
                cand = Path(a)
                art_paths.append(cand if cand.is_absolute() else (Path(ckpt_dir) / cand))
        return record_checkpoint(
            project_id,
            task_id,
            run_token,
            completed_findings=data.get("completed_findings") if isinstance(data.get("completed_findings"), list) else None,
            intermediate_artifacts=art_paths or None,
            remaining_objectives=data.get("remaining_objectives") if isinstance(data.get("remaining_objectives"), list) else None,
            stage=str(data.get("stage") or "in_progress")[:64],
        )
    except Exception:
        return None


def _extract_stream_stage_findings(stdout_text, agent):
    """Extract concise verified stage findings from CLI JSON-lines stdout (read-only child safe)."""
    found = []
    for line in (stdout_text or "").splitlines():
        s = line.strip()
        if not s or not s.startswith("{"):
            continue
        try:
            item = json.loads(s)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        text = None
        if agent == "codex" and item.get("type") == "item.completed":
            msg = item.get("item") or {}
            if isinstance(msg, dict) and msg.get("type") == "agent_message":
                text = msg.get("text")
        elif item.get("event") in ("stage", "step_completed", "assistant", "message"):
            text = item.get("text") or item.get("content") or (item.get("message") if isinstance(item.get("message"), str) else None)
            if text is None and isinstance(item.get("data"), dict):
                text = item["data"].get("text") or item["data"].get("finding")
        if isinstance(text, str) and text.strip():
            # Never duplicate identical entries or store unbounded blobs
            cleaned = text.strip()[:400]
            if cleaned not in found:
                found.append(cleaned)
    return found


def _record_checkpoint_from_stdout(project_id, task_id, run_token, ckpt_dir, stdout_text, agent):
    """Parent-process checkpoint capture from structured CLI stdout (preserves read-only sandbox).

    Writes IMMUTABLE content-addressed stage files (`stream_stage_<sha12>.txt`) so subsequent
    stream events NEVER overwrite or invalidate previously recorded artifact SHA-256 hashes.
    """
    if not run_token or not ckpt_dir or not stdout_text:
        return None
    import hashlib as _hashlib
    findings = _extract_stream_stage_findings(stdout_text, agent)
    if not findings:
        return None
    try:
        stage_files = []
        for f_txt in findings:
            blob = f_txt.encode("utf-8")
            sha12 = _hashlib.sha256(blob).hexdigest()[:12]
            sf = Path(ckpt_dir) / f"stream_stage_{sha12}.txt"
            if not sf.exists():
                sf.write_bytes(blob)
            stage_files.append(sf)
        return record_checkpoint(
            project_id,
            task_id,
            run_token,
            completed_findings=findings,
            intermediate_artifacts=stage_files,
            stage="stream_captured",
        )
    except Exception:
        return None


def record_checkpoint(
    project_id,
    task_id,
    run_token,
    *,
    completed_findings=None,
    intermediate_artifacts=None,
    remaining_objectives=None,
    stage="in_progress",
):
    """Durably persist fenced mid-execution research progress before a timeout occurs."""
    import hashlib as _hashlib
    with store.transaction() as db:
        init(db)
        row = db.execute(
            "SELECT * FROM dispatch17 WHERE project_id=? AND task_id=? AND run_token=? AND state='RUNNING'",
            (project_id, task_id, run_token),
        ).fetchone()
        if not row:
            return {"ok": False, "reason": "fenced_out_or_not_running"}
        ctx = json.loads(row["context"])
        prior = ctx.get("checkpoint") if isinstance(ctx.get("checkpoint"), dict) else {}
        input_id = _checkpoint_input_identity(project_id, task_id, row["prompt"])
        findings = list(prior.get("completed_findings") or [])
        if completed_findings:
            for item in completed_findings:
                s = str(item).strip()
                if s and s not in findings:
                    findings.append(s)
        artifacts = list(prior.get("intermediate_artifacts") or [])
        if intermediate_artifacts:
            allowed_dir = _task_checkpoint_dir(project_id, task_id)
            for ap in intermediate_artifacts:
                p = Path(ap)
                if p.is_symlink() or not p.is_file():
                    raise ValueError(f"intermediate artifact missing or symlink: {ap}")
                rp = p.resolve()
                if not rp.is_relative_to(allowed_dir):
                    raise ValueError(f"intermediate artifact escapes task checkpoint scope: {ap}")
                raw = rp.read_bytes()
                sha = _hashlib.sha256(raw).hexdigest()
                entry = {"name": rp.name, "path": str(rp), "bytes": len(raw), "sha256": sha}
                if not any(a.get("name") == entry["name"] and a.get("sha256") == sha for a in artifacts):
                    artifacts.append(entry)
        remaining = list(remaining_objectives) if remaining_objectives is not None else list(prior.get("remaining_objectives") or [])
        ctx["checkpoint"] = {
            **prior,
            "schema_version": 1,
            "input_identity": input_id,
            "generation": int(row["attempts"] or 0),
            "completed_findings": findings,
            "intermediate_artifacts": artifacts,
            "remaining_objectives": remaining,
            "worker_identity": ctx.get("worker_identity"),
            "last_run_token": run_token,
            "stage": str(stage),
            "checkpoint_at": round(time.time(), 2),
        }
        db.execute(
            "UPDATE dispatch17 SET context=? WHERE project_id=? AND task_id=? AND run_token=?",
            (json.dumps(ctx), project_id, task_id, run_token),
        )
        return {"ok": True, "checkpoint": dict(ctx["checkpoint"])}


def load_verified_checkpoint(row):
    """Validate checkpoint input_identity and intermediate artifact SHA-256 digests."""
    import hashlib as _hashlib
    ctx = json.loads(row["context"]) if isinstance(row.get("context"), str) else (row.get("context") or {})
    cp = ctx.get("checkpoint")
    if not isinstance(cp, dict):
        return None
    expected_id = _checkpoint_input_identity(row["project_id"], row["task_id"], row["prompt"])
    if cp.get("input_identity") != expected_id:
        return None
    verified_arts = []
    for art in (cp.get("intermediate_artifacts") or []):
        if not isinstance(art, dict) or not art.get("path") or not art.get("sha256"):
            return None
        p = Path(art["path"])
        if not p.is_file() or p.is_symlink():
            return None
        if _hashlib.sha256(p.read_bytes()).hexdigest() != art["sha256"]:
            return None
        verified_arts.append(art)
    return {**cp, "intermediate_artifacts": verified_arts}


def _execute_cli(row, *, response_schema, lease_fd=None):
    agent = row["agent_id"]
    exe = shutil.which(executable(agent))
    if not exe:
        raise OSError(f"{agent} executable unavailable")
    context = json.loads(row["context"])
    if context.get("peer181"):
        plan = context["plan"]
        response_schema = response_schema | {"properties": response_schema["properties"] | {
            "next_step": {"type": "string", "enum": [plan]}
        }}
        row = row | {"prompt": row["prompt"] + "\nReturn only a JSON object with finding (two concise sentences) "
                     + "and next_step set to " + json.dumps(plan) + "."}
    if context["deadline"] is not None:
        context["seconds_remaining"] = max(0, int(context["deadline"] - time.time()))
    context.pop("deadline")
    import execution_policy
    policy = (context.get("execution_policy") or "RESEARCH").strip().upper()
    authorized_policies = tuple(context.get("authorized_policies") or ("RESEARCH",))
    policy = execution_policy.validate_policy(policy, authorized_policies)
    ws_dir = None
    if policy in ("EXECUTION", "EVOLUTION"):
        ws_dir = execution_policy.resolve_workspace(
            context.get("authorized_workspace"),
            context.get("allowed_root") or str(Path(context.get("authorized_workspace", "")).parent),
        )
    # Never leak raw/unverified checkpoint content into the serialized prompt context.
    context.pop("checkpoint", None)
    cp = load_verified_checkpoint(row)
    if isinstance(cp, dict):
        cp_lines = []
        if cp.get("completed_findings"):
            cp_lines.append("Prior stage notes (unverified CLI output; verify before citing):\n- " + "\n- ".join(str(x)[:300] for x in cp["completed_findings"]))
        if cp.get("intermediate_artifacts"):
            cp_lines.append("Verified intermediate artifacts:\n- " + "\n- ".join(f"{a['name']} (sha256={a['sha256'][:12]})" for a in cp["intermediate_artifacts"]))
        if cp.get("remaining_objectives"):
            cp_lines.append("Remaining objectives:\n- " + "\n- ".join(str(x)[:240] for x in cp["remaining_objectives"]))
        if cp.get("resume_hint"):
            cp_lines.append(str(cp["resume_hint"])[:600])
        if cp_lines:
            row = row | {"prompt": row["prompt"] + "\n\n[Verified Checkpoint Resume]\n" + "\n".join(cp_lines)}
    prompt = execution_policy.prompt_for_policy(policy, row["prompt"], context, workspace_dir=ws_dir)
    timeout = row["timeout"]
    supervisor = shutil.which("timeout")
    if not supervisor:
        raise OSError("GNU timeout is required for independent CLI supervision")
    environment = os.environ.copy()
    environment.update(CUDA_VISIBLE_DEVICES="", NVIDIA_VISIBLE_DEVICES="void")
    ckpt_dir = None
    if row.get("project_id") and row.get("task_id"):
        try:
            ckpt_dir = _task_checkpoint_dir(row["project_id"], row["task_id"])
            ckpt_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            environment["DUO_CHECKPOINT_DIR"] = str(ckpt_dir)
            environment["DUO_CHECKPOINT_FILE"] = str(ckpt_dir / "progress.json")
        except Exception:
            ckpt_dir = None
    schema = json.dumps(response_schema)
    with tempfile.TemporaryDirectory(prefix="duo17-dispatch-") as tmp_cwd:
        cwd = str(ws_dir) if ws_dir is not None else tmp_cwd
        if agent == "codex":
            Path(tmp_cwd, "result.schema.json").write_text(schema, encoding="utf-8")
            sandbox_mode = "workspace-write" if ws_dir is not None else "read-only"
            command = [exe, "exec", "--ephemeral", "--sandbox", sandbox_mode, "--skip-git-repo-check",
                       "--json", "--output-schema", str(Path(tmp_cwd, "result.schema.json"))]
            if ws_dir is not None:
                command += ["-C", cwd]
            command += agent_protocol19.cli_model_args(agent, context.get("runtime19"))
            if (context.get("runtime19") or {}).get("cli_restricted191"):
                command += ["--ignore-user-config", "--disable", "shell_tool", "--disable", "hooks"]
            command.append("-")
            input_text = prompt
        else:
            mode = "accept-edits" if ws_dir is not None else "plan"
            command = [exe, "--no-server", "--sandbox", "--mode", mode, "--disable-slash-commands",
                       "--print-timeout", f"{timeout}s", "--output-format", "stream-json",
                       "--json-schema", schema]
            if ws_dir is not None:
                command += ["--add-dir", cwd]
            command += agent_protocol19.cli_model_args(agent, context.get("runtime19"),
                                                       peer_default=bool(context.get("peer181")))
            command += ["-p", prompt]
            input_text = None
        command = [supervisor, "--kill-after=5s", f"{timeout}s", *command]
        with subprocess.Popen(command, cwd=cwd, env=environment, text=True, start_new_session=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              pass_fds=() if lease_fd is None else (lease_fd,)) as proc:
            # Atomically persist trusted OS worker identity (host, boot_id, pid, pgid, start_time)
            # bound to the active run_token so later reaping can verify actual exit + no surviving descendants.
            _wi = capture_worker_identity(proc.pid)
            if _wi and row.get("run_token"):
                try:
                    with store.transaction() as _db:
                        _cur = _db.execute(
                            "SELECT context FROM dispatch17 WHERE project_id=? AND task_id=? AND run_token=?",
                            (row["project_id"], row["task_id"], row["run_token"]),
                        ).fetchone()
                        if _cur:
                            _c = json.loads(_cur["context"]) if _cur["context"] else {}
                            _c["worker_identity"] = _wi
                            _db.execute(
                                "UPDATE dispatch17 SET context=? WHERE project_id=? AND task_id=? AND run_token=?",
                                (json.dumps(_c), row["project_id"], row["task_id"], row["run_token"]),
                            )
                except Exception:
                    pass
            cancellable = row.get("task_id") and (context.get("runtime19") or {}).get("cli_restricted191")
            deadline = time.monotonic() + timeout + 6
            stdout_chunks = []
            stderr_chunks = []
            import threading as _threading

            def _drain(stream, bucket):
                try:
                    for line in iter(stream.readline, ""):
                        bucket.append(line)
                except Exception:
                    pass
                finally:
                    try:
                        stream.close()
                    except Exception:
                        pass

            if input_text is not None and proc.stdin is not None:
                try:
                    proc.stdin.write(input_text)
                    proc.stdin.flush()
                except Exception:
                    pass
            if proc.stdin is not None:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
            t_out = _threading.Thread(target=_drain, args=(proc.stdout, stdout_chunks), daemon=True)
            t_err = _threading.Thread(target=_drain, args=(proc.stderr, stderr_chunks), daemon=True)
            t_out.start()
            t_err.start()

            timed_out = False
            cancelled = False
            last_stream_len = 0
            while proc.poll() is None:
                if cancellable:
                    with store.transaction(write=False) as db:
                        state = db.execute("SELECT reason FROM dispatch17 WHERE task_id=? AND run_token=?",
                                           (row["task_id"], row["run_token"])).fetchone()
                    if state and state["reason"] == "execution cancellation requested":
                        cancelled = True
                        break
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                if ckpt_dir is not None and row.get("run_token"):
                    if os.environ.get("DUO_ENABLE_STREAM_CHECKPOINT") == "1" and len(stdout_chunks) > last_stream_len:
                        last_stream_len = len(stdout_chunks)
                        _record_checkpoint_from_stdout(
                            row["project_id"], row["task_id"], row["run_token"], ckpt_dir, "".join(stdout_chunks), agent
                        )
                    _flush_cli_checkpoint_file(row["project_id"], row["task_id"], row["run_token"], ckpt_dir)
                time.sleep(0.25)

            if cancelled or timed_out:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass
            t_out.join(timeout=2)
            t_err.join(timeout=2)
            stdout = "".join(stdout_chunks)
            stderr = "".join(stderr_chunks)
            if ckpt_dir is not None and row.get("run_token"):
                if os.environ.get("DUO_ENABLE_STREAM_CHECKPOINT") == "1" and stdout:
                    _record_checkpoint_from_stdout(
                        row["project_id"], row["task_id"], row["run_token"], ckpt_dir, stdout, agent
                    )
                _flush_cli_checkpoint_file(row["project_id"], row["task_id"], row["run_token"], ckpt_dir)
            if cancelled or timed_out:
                return None, None, "execution cancelled" if cancelled else "CLI timed out", None
            return parse_result(agent, stdout, stderr, proc.returncode, response_schema=response_schema)


def extract_verified_model(stdout):
    """Extract an execution model identifier only when explicitly reported by CLI JSON."""
    for line in stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        for candidate in (item.get("model"), (item.get("result") or {}).get("model") if isinstance(item.get("result"), dict) else None):
            if isinstance(candidate, str) and agent_protocol19.SAFE_MODEL.fullmatch(candidate):
                return candidate
    return None


def parse_result(agent, stdout, stderr, code, *, response_schema=SCHEMA):
    session = None
    result = None
    fallback = None
    agy_status = None
    for line in stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        if item.get("type") in {"thread.started", "system", "result"}:
            session = item.get("thread_id") or item.get("session_id") or session
        message = item.get("item") or {}
        if agent == "codex" and item.get("type") == "item.completed" and message.get("type") == "agent_message":
            result = message.get("text")
        if agent in {"agy", "claude"} and item.get("event") == "result" and isinstance(item.get("result"), dict):
            payload = item["result"]
            session = payload.get("conversation_id")
            agy_status = payload.get("status")
            if agy_status == "SUCCESS":
                result = payload.get("structured_output")
                fallback = payload.get("response")
    if code == 124:
        return None, session, "CLI timed out", code
    if code != 0:
        # Persist stable categories. CLI error output may contain account details.
        output = (stdout + stderr).lower()
        reason = "quota exhausted" if re.search(r"quota|rate.limit|usage limit|resource_exhausted", output) else "CLI exited with an error"
        return None, session, reason, code
    if agy_status and agy_status != "SUCCESS" and re.fullmatch(r"[A-Z_]{3,40}", str(agy_status)):
        if any(token in agy_status for token in ("QUOTA", "RATE_LIMIT", "RESOURCE_EXHAUSTED")):
            return None, session, "quota exhausted", code
        return None, session, "agy terminal status " + agy_status, code

    def validate(value):
        return (isinstance(value, dict) and set(value) == set(response_schema["required"])
                and all(isinstance(text, str) and text.strip() and len(text) <= 4000 for text in value.values())
                and all("enum" not in definition or value[key] in definition["enum"]
                        for key, definition in response_schema["properties"].items()))

    verified = extract_verified_model(stdout)
    for candidate in (result, fallback):
        if validate(candidate):
            return (dict(candidate, _verified_model=verified) if verified else candidate), session, "", code
        if isinstance(candidate, str):
            decoder = json.JSONDecoder()
            text = candidate[-16000:]
            for index in reversed([match.start() for match in re.finditer(r"\{", text)]):
                try:
                    data, _ = decoder.raw_decode(text, index)
                except ValueError:
                    continue
                if validate(data):
                    return (dict(data, _verified_model=verified) if verified else data), session, "", code
    return None, session, "invalid structured response", code


def choose_recovery(row, *, failure_kind="crash", checkpoint_path=None, input_version="v1",
                    idempotent=True, host_available=True, alt_host_ready=False, fenced=True):
    """RI-004: Delegate capability-aware recovery selection to recovery_contract using dispatch17 row identity."""
    import recovery_contract as rc
    ctx = json.loads(row["context"]) if isinstance(row["context"], str) and row["context"] else (row["context"] or {})
    verify_ctx = {k: v for k, v in ctx.items() if k not in ("resume_from", "worker_identity")} if isinstance(ctx, dict) else ctx
    ckpt_ok = False
    ckpt_reason = "missing_checkpoint"
    ckpt_payload = None
    if checkpoint_path:
        ckpt_ok, ckpt_reason, ckpt_payload = rc.verify_checkpoint(
            checkpoint_path,
            expected_task_id=row["task_id"],
            expected_input_version=input_version,
            expected_context_obj=verify_ctx,
            quarantine=True,
        )
    retry_limit = int(row["retry_limit"]) if row["retry_limit"] is not None else 1
    decision = rc.choose_recovery_strategy(
        failure_kind=failure_kind,
        attempts=int(row["attempts"] or 0),
        retry_limit=retry_limit,
        checkpoint_verified=ckpt_ok,
        idempotent=idempotent,
        host_available=host_available,
        alt_host_ready=alt_host_ready,
        fenced=fenced,
    )
    decision["checkpoint_reason"] = ckpt_reason
    decision["checkpoint_payload"] = ckpt_payload
    return decision


def recover_task(db, row, *, failure_kind="crash", checkpoint_path=None, input_version="v1",
                 idempotent=True, host_available=True, alt_host_ready=False, fenced=True,
                 retry_delay=30, now=None):
    """RI-004: Apply choose_recovery() to a stale RUNNING or failed dispatch17 row in the given DB.

    Workload-agnostic and side-effect-safe:
    - Verifies optional checkpoint_path via recovery_contract (quarantining corrupt/mismatched files).
    - resume_checkpoint: requeues with verified resume_from metadata injected into context.
    - safe_retry / reassign_host: requeues only when within retry_limit and fenced.
    - explicit_block / replan: escalates/stops (FAILED) without requeuing.
    """
    row_map = dict(row)
    project_id = row_map["project_id"]
    task_id = row_map["task_id"]
    attempts = int(row_map.get("attempts") or 0)
    retry_limit = int(row_map["retry_limit"]) if row_map.get("retry_limit") is not None else 1
    now = time.time() if now is None else now
    raw_ctx = row_map.get("context")
    ctx = json.loads(raw_ctx) if isinstance(raw_ctx, str) and raw_ctx else dict(raw_ctx or {})

    decision = choose_recovery(
        row_map,
        failure_kind=failure_kind,
        checkpoint_path=checkpoint_path,
        input_version=input_version,
        idempotent=idempotent,
        host_available=host_available,
        alt_host_ready=alt_host_ready,
        fenced=fenced,
    )
    strategy = decision["strategy"]
    reason = decision["reason"]
    ckpt_reason = decision["checkpoint_reason"]
    ckpt_payload = decision.get("checkpoint_payload")

    requeued = False
    new_state = "FAILED"
    resume_from = None
    if strategy == "resume_checkpoint" and ckpt_payload and ckpt_reason == "verified" and attempts <= retry_limit:
        resume_from = {
            "task_id": ckpt_payload["task_id"],
            "input_version": ckpt_payload["input_version"],
            "context_fp": ckpt_payload["context_fp"],
            "last_step": ckpt_payload["last_step"],
            "state": ckpt_payload.get("state"),
            "artifact_path": ckpt_payload.get("artifact_path"),
            "artifact_sha256": ckpt_payload.get("artifact_sha256"),
            "checkpoint_path": str(checkpoint_path) if checkpoint_path else None,
        }
        ctx["resume_from"] = resume_from
        new_state = "QUEUED"
        requeued = True
    elif strategy in ("safe_retry", "reassign_host") and attempts <= retry_limit and fenced:
        new_state = "QUEUED"
        requeued = True
    else:
        if strategy in ("resume_checkpoint", "safe_retry", "reassign_host"):
            reason = "cannot_safely_requeue"
        new_state = "FAILED"
        requeued = False

    retry_at = (now + retry_delay) if requeued else 0
    where = "WHERE project_id=? AND task_id=?"
    params = [new_state, json.dumps(ctx, allow_nan=False), reason, retry_at, project_id, task_id]
    if row_map.get("state") in ACTIVE and row_map.get("run_token") is not None:
        where += " AND state IN ('DISPATCHED','RUNNING') AND run_token=?"
        params.append(row_map["run_token"])
    updated = db.execute(
        f"""UPDATE dispatch17
            SET state=?, context=?, reason=?, retry_at=?, run_token=NULL, expires=NULL
            {where}""",
        params,
    )
    if updated.rowcount != 1:
        return {
            "task_id": task_id,
            "project_id": project_id,
            "strategy": strategy,
            "state": "STALE",
            "requeued": False,
            "reason": "row_state_changed",
            "checkpoint_reason": ckpt_reason,
            "resume_from": None,
            "context": ctx,
            "decision": decision,
        }
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='research17_events'").fetchone():
        store.event(
            db,
            "recovery",
            {
                "strategy": strategy,
                "state": new_state,
                "requeued": requeued,
                "reason": reason,
                "checkpoint_reason": ckpt_reason,
                "failure_kind": failure_kind,
                "fenced": bool(fenced),
                "idempotent": bool(idempotent),
            },
            project_id,
            task_id,
            identity=[task_id, attempts, strategy, reason, ckpt_reason],
        )
    return {
        "task_id": task_id,
        "project_id": project_id,
        "strategy": strategy,
        "state": new_state,
        "requeued": requeued,
        "reason": reason,
        "checkpoint_reason": ckpt_reason,
        "resume_from": resume_from,
        "context": ctx,
        "decision": decision,
    }


def _finish(row, result, session, reason, code):
    project, task, token = row["project_id"], row["task_id"], row["run_token"]
    verified_model = result.pop("_verified_model", None) if isinstance(result, dict) else None
    with store.transaction() as db:
        init(db)
        current = db.execute(
            "SELECT * FROM dispatch17 WHERE project_id=? AND task_id=? AND run_token=? AND state='RUNNING'",
            (project, task, token),
        ).fetchone()
        if not current:
            return {"state": "STALE", "task": task}
        context = json.loads(current["context"])
        deferred = (context.get("peer181") or context.get("runtime19")) and reason in {
            "agent busy", "quota exhausted", "tool resource unavailable"}
        cancelled = current["reason"] == "execution cancellation requested"
        if cancelled:
            reason, result = "execution cancelled", None
        outcome_class = None
        if not cancelled and result:
            try:
                import execution_policy as _ep
                outcome_class = _ep.classify_outcome(0, result, reason)
            except Exception:
                outcome_class = None
        if cancelled:
            state = "CANCELLED"
        elif result and outcome_class == "BLOCKED":
            state = "BLOCKED"
            reason = reason or "blocked_no_tool_access"
        elif result and outcome_class == "WAITING_FOR_QUOTA":
            state = "QUEUED"
            reason = reason or "quota exhausted"
            deferred = True
        elif result:
            state = "COMPLETED"
        elif deferred or not context.get("tool191") and current["attempts"] <= current["retry_limit"]:
            state = "QUEUED"
        else:
            state = "FAILED"
        if deferred:
            db.execute("UPDATE dispatch17 SET attempts=attempts-1 WHERE project_id=? AND task_id=?", (project, task))
        if state == "QUEUED" and reason == "CLI timed out":
            import hashlib as _hashlib
            prior_cp = context.get("checkpoint") if isinstance(context.get("checkpoint"), dict) else {}
            input_id = _hashlib.sha256(f"{project}|{task}|{row['prompt']}".encode("utf-8")).hexdigest()
            existing_findings = list(prior_cp.get("completed_findings") or [])
            existing_artifacts = list(prior_cp.get("intermediate_artifacts") or [])
            remaining_objs = list(prior_cp.get("remaining_objectives") or [str(row["prompt"])[:240]])
            context["checkpoint"] = {
                **prior_cp,
                "schema_version": 1,
                "input_identity": input_id,
                "completed_findings": existing_findings,
                "intermediate_artifacts": existing_artifacts,
                "remaining_objectives": remaining_objs,
                "worker_identity": context.get("worker_identity"),
                "last_run_token": token,
                "stage": "timeout_recovery",
                "failed_attempt": int(current["attempts"]),
                "timeout_s": int(current["timeout"]),
                "reason": "CLI timed out",
                "checkpoint_at": round(time.time(), 2),
                "resume_hint": (
                    f"Previous bounded step (attempt {int(current['attempts'])}, {int(current['timeout'])}s) timed out. "
                    f"input_sha={input_id[:12]}, completed_findings={len(existing_findings)}, "
                    f"intermediate_artifacts={len(existing_artifacts)}. "
                    "Continue concisely from verified state without repeating broad exploration."
                ),
            }
        db.execute(
            """UPDATE dispatch17 SET state=?,result=?,session_id=?,reason=?,exit_code=?,retry_at=?,context=?
               WHERE project_id=? AND task_id=?""",
            (state, json.dumps(result) if result else None, session, reason, code,
             time.time() + (300 if reason == "quota exhausted" else 30),
             json.dumps(context), project, task),
        )
        store.event(db, "watch", dict(state=state, reason=reason, exit_code=code,
                    verified_model=verified_model), project, task, identity=token)
        if context.get("tool191"):
            store.event(db, "tool_completion", {"tool_id": context["tool191"]["id"], "state": state,
                         "reason": reason, "exit_code": code, "artifacts": (result or {}).get("artifacts", [])},
                        project, task, identity=token)
        if not result:
            return {"state": state, "task": task, "reason": reason}
        store.event(db, "evaluate", {"artifact": "structured_result", "validated": True}, project, task)
        conv_id = context.get("conversation_id")
        if conv_id and isinstance(result, dict) and result.get("finding"):
            try:
                import sync114
                rec = sync114.read(db, conv_id)
                body = rec.get("body") if rec else None
                marker = f"task:{task[:8]}"
                if isinstance(body, dict) and isinstance(body.get("rows"), list):
                    if not any(marker in str(r[0]) for r in body["rows"] if isinstance(r, list) and r):
                        body["rows"].append([f"綜合結論 ({marker})", str(result["finding"]), row["agent_id"] or "agent"])
                        sync114.put(db, conv_id, rec["revision"] + 1, body)
                        store.event(db, "conv_delivered", {"conversation_id": conv_id, "marker": marker}, project, task)
            except Exception as exc:
                store.event(db, "conv_delivery_error", {"conversation_id": conv_id, "error": str(exc)[:200]}, project, task)
        try:
            _, policy = scope(db, project)
        except ValueError:
            policy = None
        context["previous_round"] = {"task_id": task, "agent": row["agent_id"], "session_id": session, "result": result}
        next_task = None
        if policy and not (context.get("peer181") or context.get("runtime19")) and (context["deadline"] is None or context["deadline"] > time.time()):
            next_task = insert(
                db, project, research117.fingerprint([task, "next-round"]),
                "Independently check the prior recommendation against the original evidence. "
                "Identify the highest-value validation or protocol correction.",
                context, row["round"] + 1, row["priority"], policy,
            )
        store.event(db, "decide", {"next_task": next_task}, project, task)
        return {"state": state, "task": task, "agent": row["agent_id"], "session": session,
                "exit_code": code, "result": result, "next_task": next_task}


def _watch_experiments():
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            return
        events = db.execute(
            """SELECT e.project,e.task,e.body,e.seq FROM research17_events e
               JOIN orch_projects p ON p.id=e.project
               WHERE e.kind='experiment_evaluate' AND p.mode='managed' AND p.owner='duo'
                 AND json_extract(p.config,'$.dispatch17.mode') IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM research17_events w WHERE w.kind='wake' AND w.task=e.task
                                 AND w.project=e.project AND json_extract(w.body,'$.source')=e.seq)
               ORDER BY e.seq LIMIT 20"""
        ).fetchall()
    for event in events:
        payload = json.loads(event["body"])
        if isinstance(payload["result"], dict) and payload["result"]:
            try:
                task = observe(event["project"], "experiment_completed",
                               {"task": event["task"], "result": payload["result"]},
                               checkpoint=payload["checkpoint"])
            except ValueError:
                task = None
        else:
            task = None
        with store.transaction() as db:
            store.event(db, "wake", {"source": event["seq"], "dispatch_task": task}, event["project"], event["task"])


def tick(*, execute=None, availability=None, project=None, fence_verifier=_DEFAULT_FENCE_VERIFIER):
    _fv = verify_local_worker_exited if fence_verifier is _DEFAULT_FENCE_VERIFIER else fence_verifier
    with store.transaction() as db:
        init(db)
        # Deterministic maintenance ALWAYS runs regardless of model quota availability.
        _reap_expired_leases(db, time.time(), fence_verifier=_fv)
    if project is None:
        _watch_experiments()
    pending = [row for row in status(project) if row["state"] in {"QUEUED", *ACTIVE}]
    if not pending:
        return {"state": "IDLE"}
    quota_routes = None
    has_tools = any(json.loads(row["context"]).get("tool191") for row in pending)
    if availability is None and any(not json.loads(row["context"]).get("tool191") for row in pending):
        quota = orch.quota_status(force=True)
        quota_routes = {agent: False if quota["all_exhausted"] else quota["available"].get(provider)
                        for agent, provider in AGENTS.items()}
        availability = {
            agent: bool(shutil.which(executable(agent))) and quota["available"].get(provider) is not False
            and not quota["all_exhausted"] and (agent != "codex" or not studio.paused())
            for agent, provider in AGENTS.items()
        }
    availability = {**(availability or {}), "tool": has_tools}
    row = _take(availability, project, quota_routes, fence_verifier=_fv)
    if not row:
        return {"state": "IDLE"}
    with store.transaction() as db:
        updated = db.execute("UPDATE dispatch17 SET state='RUNNING' WHERE run_token=? AND state='DISPATCHED'", (row["run_token"],))
        if updated.rowcount != 1:
            return {"state": "IDLE"}
    try:
        if json.loads(row["context"]).get("tool191"):
            import tool_runtime191
            outcome = (execute or tool_runtime191.execute)(row)
        else:
            outcome = (execute or execute_cli)(row)
    except (OSError, ValueError):
        outcome = None, None, "CLI could not run", None
    return _finish(row, *outcome)


def replay_pending_deliveries(limit=20):
    """Idempotently deliver any COMPLETED tasks with conversation_id not yet present in topics114."""
    delivered = 0
    with store.transaction() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='topics114'").fetchone():
            return 0
        rows = db.execute(
            """SELECT project_id, task_id, agent_id, result, json_extract(context,'$.conversation_id') AS cid
               FROM dispatch17
               WHERE state='COMPLETED' AND result IS NOT NULL
                 AND json_extract(context,'$.conversation_id') IS NOT NULL
               ORDER BY rowid DESC LIMIT ?""", (limit,)
        ).fetchall()
        import sync114
        for r in rows:
            try:
                res = json.loads(r["result"])
                finding = res.get("finding") if isinstance(res, dict) else None
                if not finding:
                    continue
                rec = sync114.read(db, r["cid"])
                body = rec.get("body") if rec else None
                marker = f"task:{r['task_id'][:8]}"
                if isinstance(body, dict) and isinstance(body.get("rows"), list):
                    if not any(marker in str(item[0]) for item in body["rows"] if isinstance(item, list) and item):
                        body["rows"].append([f"綜合結論 ({marker})", str(finding), r["agent_id"] or "agent"])
                        sync114.put(db, r["cid"], rec["revision"] + 1, body)
                        store.event(db, "conv_delivered", {"conversation_id": r["cid"], "marker": marker, "replayed": True}, r["project_id"], r["task_id"])
                        delivered += 1
            except Exception as exc:
                store.event(db, "conv_delivery_error", {"conversation_id": r["cid"], "error": str(exc)[:200]}, r["project_id"], r["task_id"])
    return delivered


def summary():
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            """SELECT project_id,task_id,owner,agent_id,state,approval_state,reason,round
               FROM dispatch17 ORDER BY rowid DESC LIMIT 50"""
        )]


def status(project=None):
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            return []
        query = "SELECT * FROM dispatch17"
        return [dict(row) for row in db.execute(query + (" WHERE project_id=?" if project else "") + " ORDER BY rowid",
                                                (project,) if project else ())]
