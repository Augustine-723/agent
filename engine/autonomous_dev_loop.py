"""Persistent, lock-guarded autonomous development loop runner for DuoAI.

Safety & efficiency invariants:
- Exclusive fcntl.flock() lock prevents overlapping runs and recursive spawning.
- Zero LLM calls when paused, locked, low on resources, or when no pending objective exists (dormant).
- Runs strictly inside the isolated research worktree (/home/augustine/DuoAI-semantic-core);
  never touches frozen production (release/duo-autonomy-rc1 @ 22685a4).
- Persists durable execution receipts and checkpoints after every session.
- Sends Discord notifications via discord_notify.py only on meaningful completion/blocker.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

DEFAULT_ROOT = Path("/home/augustine/DuoAI-semantic-core")
DEFAULT_STATE_DIR = Path.home() / ".duo-research"
DEFAULT_LOCK = DEFAULT_STATE_DIR / "autodev.lock"
DEFAULT_STATE = DEFAULT_STATE_DIR / "autodev_state.json"
DEFAULT_BACKLOG = DEFAULT_STATE_DIR / "autodev_backlog.json"
DEFAULT_RECEIPTS = DEFAULT_STATE_DIR / "autodev_receipts"


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _check_host_headroom(min_mem_mb=1536):
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                kb = int(line.split()[1])
                if kb / 1024.0 < min_mem_mb:
                    return False, f"low_mem:{int(kb / 1024)}MB"
                break
    except Exception:
        pass
    load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0
    ncpu = os.cpu_count() or 1
    if load1 > ncpu * 1.5:
        return False, f"high_load:{load1:.2f}"
    return True, "ok"


def _git_head(repo_root: Path):
    try:
        p = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo_root, capture_output=True, text=True, timeout=5)
        return p.stdout.strip() if p.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def _fetch_origin(repo_root: Path):
    try:
        subprocess.run(["git", "fetch", "origin", "--prune"], cwd=repo_root, capture_output=True, text=True, timeout=20)
    except Exception:
        pass


def _notify_discord(level, event_key, summary):
    luna_py = Path("/home/augustine/midnight-luna/.venv/bin/python")
    notifier = DEFAULT_ROOT / "engine" / "discord_notify.py"
    if not luna_py.is_file() or not notifier.is_file():
        return {"ok": False, "reason": "notifier_unavailable"}
    try:
        p = subprocess.run(
            [str(luna_py), str(notifier), "--level", level, "--event-key", event_key, "--summary", summary],
            cwd=str(DEFAULT_ROOT / "engine"),
            capture_output=True,
            text=True,
            timeout=40,
        )
        return json.loads((p.stdout or "{}").strip()) if p.returncode == 0 else {"ok": False, "rc": p.returncode}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}


_TOOL_BLOCK_MARKERS = (
    "sandbox blocked",
    "access request was rejected",
    "couldn't read the files",
    "couldn’t read the files",
    "permission_denied",
    "blocked_by_instruction_conflict",
    "cannot execute",
    "no tools available",
)


def _is_tool_blocked(out: str, err: str):
    blob = f"{out}\n{err}".lower()
    return any(m in blob for m in _TOOL_BLOCK_MARKERS)


def _run_agent(agent: str, prompt: str, repo_root: Path, timeout_s=120):
    if agent == "codex":
        exe = shutil.which("codex")
        if not exe:
            return 127, "", "codex_not_found"
        cmd = [exe, "exec", "--sandbox", "read-only", prompt]
    elif agent == "agy":
        exe = shutil.which("agy")
        if not exe:
            return 127, "", "agy_not_found"
        cmd = [exe, "-p", prompt]
    else:
        return 2, "", f"unsupported_agent:{agent}"
    try:
        p = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, timeout=timeout_s)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout_{timeout_s}s"


def tick(
    *,
    repo_root: Path = DEFAULT_ROOT,
    state_path: Path = DEFAULT_STATE,
    backlog_path: Path = DEFAULT_BACKLOG,
    lock_path: Path = DEFAULT_LOCK,
    receipts_dir: Path = DEFAULT_RECEIPTS,
    agent_runner=_run_agent,
    notify_fn=_notify_discord,
    check_git=True,
):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    receipts_dir.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+") as lf:
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "skipped_locked", "llm_invoked": False}

        state = _read_json(state_path, {"paused": False, "sessions": [], "last_head": None})
        if state.get("paused"):
            return {"status": "dormant_paused", "llm_invoked": False}

        backlog = _read_json(backlog_path, {"objectives": []})
        pending = [o for o in backlog.get("objectives", []) if o.get("status") == "pending"]
        if not pending:
            return {"status": "dormant_no_pending_work", "llm_invoked": False}

        ok_res, res_reason = _check_host_headroom()
        if not ok_res:
            return {"status": "paused_resource_limit", "reason": res_reason, "llm_invoked": False}

        if check_git:
            _fetch_origin(repo_root)

        obj = pending[0]
        obj_id = obj["id"]
        agent = obj.get("agent", "agy")
        prompt = obj["prompt"]
        # Inject previous receipt artifact if referenced for cross-session continuity
        if obj.get("depends_on"):
            dep_path = receipts_dir / f"{obj['depends_on']}.md"
            if dep_path.is_file():
                prior_txt = dep_path.read_text(encoding="utf-8")[:1800]
                prompt = f"Prior session receipt ({obj['depends_on']}):\n{prior_txt}\n\nTask:\n{prompt}"

        session_id = f"autodev-{uuid.uuid4().hex[:12]}"
        started_at = time.time()
        head_before = _git_head(repo_root)
        rc, out, err = agent_runner(agent, prompt, repo_root, int(obj.get("timeout_s", 120)))
        finished_at = time.time()

        tool_blocked = _is_tool_blocked(out, err)
        if tool_blocked:
            outcome = "BLOCKED_TOOL_ACCESS"
        elif rc == 0 and out:
            outcome = "COMPLETED"
        else:
            outcome = "FAILED"
        out_md = receipts_dir / f"{obj_id}.md"
        if outcome == "COMPLETED":
            out_md.write_text(f"# {obj_id} ({session_id}, agent={agent})\n\n{out}\n", encoding="utf-8")
            obj["status"] = "completed"
        else:
            obj["attempts"] = int(obj.get("attempts", 0)) + 1
            if obj["attempts"] >= int(obj.get("max_attempts", 2)):
                obj["status"] = "blocked"
        obj["last_session_id"] = session_id
        obj["updated_at"] = finished_at

        receipt = {
            "session_id": session_id,
            "objective_id": obj_id,
            "agent": agent,
            "started_at": round(started_at, 2),
            "finished_at": round(finished_at, 2),
            "duration_s": round(finished_at - started_at, 2),
            "exit_code": rc,
            "outcome": outcome,
            "head_sha": head_before,
            "receipt_file": str(out_md) if outcome == "COMPLETED" else None,
            "stdout_preview": out[:400],
            "stderr_tail": err[-240:] if rc != 0 else "",
        }
        state.setdefault("sessions", []).append(receipt)
        state["last_head"] = head_before
        state["last_tick_at"] = finished_at
        _write_json(backlog_path, backlog)
        _write_json(state_path, state)

        if outcome == "COMPLETED" and obj.get("notify_on_complete", False):
            receipt["discord_notify"] = notify_fn(
                "milestone",
                f"autodev-{session_id}",
                f"Autonomous session completed ({obj_id}, {agent}, {receipt['duration_s']}s).",
            )
        elif obj.get("status") == "blocked":
            receipt["discord_notify"] = notify_fn(
                "blocker",
                f"autodev-blocked-{obj_id}",
                f"Autonomous objective `{obj_id}` blocked after {obj['attempts']} attempts.",
            )

        return {"status": outcome.lower(), "llm_invoked": True, "receipt": receipt}


def set_paused(paused: bool, state_path: Path = DEFAULT_STATE):
    state = _read_json(state_path, {"paused": False, "sessions": [], "last_head": None})
    state["paused"] = bool(paused)
    _write_json(state_path, state)
    return {"paused": state["paused"]}


def cancel_objective(obj_id: str, backlog_path: Path = DEFAULT_BACKLOG):
    backlog = _read_json(backlog_path, {"objectives": []})
    for o in backlog.get("objectives", []):
        if o.get("id") == obj_id and o.get("status") == "pending":
            o["status"] = "canceled"
            _write_json(backlog_path, backlog)
            return {"ok": True, "id": obj_id, "status": "canceled"}
    return {"ok": False, "id": obj_id}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--pause", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--cancel", default=None)
    args = ap.parse_args()
    if args.pause:
        print(json.dumps(set_paused(True), indent=2))
    elif args.resume:
        print(json.dumps(set_paused(False), indent=2))
    elif args.cancel:
        print(json.dumps(cancel_objective(args.cancel), indent=2))
    elif args.status:
        st = _read_json(DEFAULT_STATE, {"paused": False, "sessions": []})
        bl = _read_json(DEFAULT_BACKLOG, {"objectives": []})
        print(json.dumps({"paused": st.get("paused"), "sessions": len(st.get("sessions", [])), "objectives": [{k: o.get(k) for k in ("id", "status", "agent", "last_session_id")} for o in bl.get("objectives", [])]}, indent=2))
    elif args.tick:
        print(json.dumps(tick(), indent=2, ensure_ascii=False))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
