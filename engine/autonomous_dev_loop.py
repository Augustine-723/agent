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
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

import adaptive_swarm as sw
import execution_isolation as ei
import experience_memory_bridge as emb
import goal_evaluator as ge
import quota_scheduler as qs
import swarm_coord as sc

DEFAULT_ROOT = Path(os.environ.get("DUO_AUTODEV_REPO") or os.environ.get("DUO_AUTODEV_ROOT") or "/home/augustine/DuoAI-semantic-core")
_PRODUCTION_STATE_DIR = Path.home() / ".duo-research"


def _isolated_mode():
    return (os.environ.get("DUO_AUTODEV_ISOLATED") == "1"
            or DEFAULT_STATE_DIR.resolve() != _PRODUCTION_STATE_DIR.resolve())


def _dry_run_mode():
    return os.environ.get("DUO_AUTODEV_DRY_RUN") == "1"


_OBJ_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _safe_objective_id(obj_id) -> tuple[bool, str]:
    oid = str(obj_id or "").strip()
    if not oid or ".." in oid or not _OBJ_ID_RE.fullmatch(oid):
        return False, "invalid_objective_id"
    return True, oid


def _safe_receipt_path(receipts_dir: Path, obj_id: str) -> tuple[Path | None, str | None]:
    ok, oid = _safe_objective_id(obj_id)
    if not ok:
        return None, oid
    base = receipts_dir.resolve()
    candidate = base / f"{oid}.md"
    if candidate.is_symlink():
        return None, "receipt_symlink_rejected"
    resolved = candidate.resolve()
    if resolved == base or base not in resolved.parents:
        return None, "receipt_path_escape"
    return candidate, None


def _check_repo_pin(repo_root, *, required: bool):
    """Verify DUO_AUTODEV_REPO_SHA pin. Mandatory in isolated mode; enforced in live mode when set."""
    pin = os.environ.get("DUO_AUTODEV_REPO_SHA", "").strip()
    if not pin:
        return "isolated_repo_pin_required" if required else None
    if not re.fullmatch(r"[0-9a-f]{40}", pin):
        return "repo_pin_invalid_format"
    root = Path(repo_root).resolve()
    try:
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, text=True, timeout=5).strip()
        if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
            return "isolated_repo_not_root" if required else "live_repo_not_root"
        if git("rev-parse", "HEAD") != pin:
            return "isolated_repo_pin_mismatch" if required else "live_repo_pin_mismatch"
        if git("status", "--porcelain"):
            return "isolated_repo_dirty" if required else "live_repo_dirty"
    except (OSError, subprocess.SubprocessError):
        return "isolated_repo_unavailable" if required else "live_repo_unavailable"
    return None


def _validated_notify_sink(state_dir: Path | None = None) -> tuple[Path | None, str | None]:
    """Bind DUO_NOTIFY_SINK_FILE strictly inside the authorized state directory (reject symlinks/escapes)."""
    raw = os.environ.get("DUO_NOTIFY_SINK_FILE", "").strip()
    if not raw:
        return None, None
    state_root = Path(state_dir if state_dir is not None else DEFAULT_STATE_DIR).resolve()
    cand = Path(raw)
    if cand.is_symlink():
        return None, "notify_sink_symlink_rejected"
    resolved = cand.resolve()
    if resolved == state_root or state_root not in resolved.parents:
        return None, "notify_sink_outside_state_dir"
    return resolved, None


def _isolated_preflight(repo_root, paths):
    """Check scheduler-owned paths before any mutation; not an OS sandbox."""
    state_root = DEFAULT_STATE_DIR.resolve()
    live = _PRODUCTION_STATE_DIR.resolve()
    if state_root == live or live in state_root.parents or state_root in live.parents:
        return "isolated_state_overlaps_production"
    for path in paths:
        p = Path(path)
        resolved = p.resolve()
        if resolved == state_root or state_root not in resolved.parents:
            return "isolated_path_outside_state_dir"
        if p.is_symlink():
            return "isolated_symlink_rejected"
    sink, sink_err = _validated_notify_sink(state_root)
    if sink_err:
        return sink_err
    return _check_repo_pin(repo_root, required=True)

DEFAULT_STATE_DIR = Path(os.environ.get("DUO_AUTODEV_STATE_DIR", str(Path.home() / ".duo-research")))
DEFAULT_CLI_LEASES = Path.home() / ".duo-research" / "cli-leases"
DEFAULT_LOCK = DEFAULT_STATE_DIR / "autodev.lock"
DEFAULT_STATE = DEFAULT_STATE_DIR / "autodev_state.json"
DEFAULT_BACKLOG = DEFAULT_STATE_DIR / "autodev_backlog.json"
DEFAULT_RECEIPTS = DEFAULT_STATE_DIR / "autodev_receipts"
DEFAULT_MEMORY_DB = DEFAULT_STATE_DIR / "autodev_memory.sqlite"
DEFAULT_QUOTA_LEDGER = DEFAULT_STATE_DIR / "autodev_quota_ledger.json"
DEFAULT_PROJECT_ID = "duo-autodev"
MAX_REPLANS_PER_DAY = 8
_UNSAFE_OBJ_MARKERS = (
    "deploy to production",
    "restart duo-engine",
    "modify studio.sqlite",
    "drop table",
    "rm -rf",
    "print .env",
    "expose secret",
    "disable apparmor",
)


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(obj, indent=2, ensure_ascii=False))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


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


def _git_branch(repo_root: Path):
    try:
        p = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"], cwd=repo_root,
                           capture_output=True, text=True, timeout=5)
        return p.stdout.strip() if p.returncode == 0 else "detached"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _fetch_origin(repo_root: Path):
    try:
        subprocess.run(["git", "fetch", "origin", "--prune"], cwd=repo_root, capture_output=True, text=True, timeout=20)
    except Exception:
        pass


def _notify_discord(level, event_key, summary, *, repo_root=None):
    sink_path, sink_err = _validated_notify_sink()
    if sink_err:
        return {"ok": False, "suppressed": sink_err}
    if sink_path is not None and not _dry_run_mode():
        sink_path.parent.mkdir(parents=True, exist_ok=True)
        rec = {"ts": round(time.time(), 2), "level": level, "event_key": event_key, "summary": str(summary)[:500], "isolated_sink": True}
        with open(sink_path, "a", encoding="utf-8") as sf:
            sf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return {"ok": True, "suppressed": "isolated_sink", "sink_file": str(sink_path)}
    if _dry_run_mode() or _isolated_mode():
        return {"ok": False, "suppressed": "isolated_or_dry_run"}
    repo_root = Path(repo_root) if repo_root is not None else DEFAULT_ROOT
    # Fail-safe: never deliver live Discord messages from unit/integration test runners.
    if os.environ.get("DUO_DISABLE_DISCORD_NOTIFY") == "1" or "unittest" in sys.modules or "pytest" in sys.modules:
        return {"ok": False, "suppressed": "test_env"}
    luna_py = Path("/home/augustine/midnight-luna/.venv/bin/python")
    notifier = repo_root / "engine" / "discord_notify.py"
    if not luna_py.is_file() or not notifier.is_file():
        return {"ok": False, "reason": "notifier_unavailable"}
    try:
        p = subprocess.run(
            [str(luna_py), str(notifier), "--level", level, "--event-key", event_key, "--summary", summary],
            cwd=str(repo_root / "engine"),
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


def _build_isolation_policy(
    repo_root: Path,
    *,
    readonly: bool = True,
    writable_workspace: Path | None = None,
    writable_extra_dirs: tuple[Path, ...] = (),
):
    """Build the single shared OS-level Landlock policy for tools, subprocesses, and verifiers.

    Fails closed when DUO_REQUIRE_OS_ISOLATION=1 (default) and Landlock is unavailable.
    """
    require_os = os.environ.get("DUO_REQUIRE_OS_ISOLATION", "1") == "1"
    protected_state = (DEFAULT_STATE_DIR, _PRODUCTION_STATE_DIR)
    if readonly or writable_workspace is None:
        return ei.build_research_policy(
            repo_root,
            protected_state_dirs=protected_state,
            writable_scratch_dirs=writable_extra_dirs,
            require_os_isolation=require_os,
        )
    return ei.build_workspace_policy(
        writable_workspace,
        protected_paths=(repo_root, *protected_state),
        writable_extra_dirs=writable_extra_dirs,
        require_os_isolation=require_os,
    )


def _cli_runtime_writable_dirs(agent: str) -> tuple[Path, ...]:
    """Minimal empirically verified runtime state dirs required by external CLI tools.

    Never includes the protected repository or ~/.duo-research production state.
    """
    if agent == "codex":
        codex_home = Path.home() / ".codex"
        return (Path(tempfile.gettempdir()), codex_home) if codex_home.is_dir() else ()
    return ()


def _run_agent(agent: str, prompt: str, repo_root: Path, timeout_s=120, *, lease_fd=None, isolation_policy=None):
    readonly = _isolated_mode() or os.environ.get("DUO_AUTODEV_READONLY", "1") == "1"
    if agent == "codex":
        exe = shutil.which("codex")
        if not exe:
            return 127, "", "codex_not_found"
        cmd = [exe, "exec", "--sandbox", "read-only", prompt]
    elif agent == "agy":
        exe = shutil.which("agy")
        if not exe:
            return 127, "", "agy_not_found"
        cmd = [exe, "--mode", "plan", "-p", prompt] if readonly else [exe, "-p", prompt]
    else:
        return 2, "", f"unsupported_agent:{agent}"
    pol = isolation_policy or _build_isolation_policy(
        repo_root,
        readonly=readonly,
        writable_extra_dirs=_cli_runtime_writable_dirs(agent),
    )
    try:
        p = ei.popen_isolated(
            cmd,
            pol,
            cwd=str(repo_root),
            start_new_session=True,
            pass_fds=(lease_fd,) if lease_fd is not None else (),
        )
    except ei.IsolationUnavailableError as exc:
        return 126, "", f"isolation_unavailable:{exc}"
    try:
        out, err = p.communicate(timeout=timeout_s)
        return p.returncode, (out or "").strip(), (err or "").strip()
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        return 124, "", f"timeout_{timeout_s}s"


def _context_fingerprint(repo_root: Path, backlog: dict, state: dict):
    h = hashlib.sha256()
    h.update(_git_head(repo_root).encode("utf-8"))
    for name in ("PRODUCT_MASTER_SPEC.md", "PRODUCT_STATE.md", "RESEARCH_ISSUES.md"):
        p = repo_root / name
        if p.is_file():
            h.update(p.read_bytes())
    done_ids = [f"{o.get('id')}:{o.get('status')}:{o.get('last_session_id')}" for o in backlog.get("objectives", [])]
    h.update("|".join(done_ids).encode("utf-8"))
    return h.hexdigest()[:16]


def _extract_json_obj(text: str):
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S).strip()
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _is_safe_generated_objective(obj: dict, existing_ids: set):
    oid = str(obj.get("id") or "").strip()
    prompt = str(obj.get("prompt") or "").strip()
    if not oid or not re.fullmatch(r"[a-z0-9][a-z0-9-]{3,63}", oid):
        return False, "invalid_id"
    if oid.casefold() in existing_ids:
        return False, "duplicate_id"
    if len(prompt) < 20 or len(prompt) > 1500:
        return False, "invalid_prompt_length"
    low = prompt.lower()
    if any(bad in low for bad in _UNSAFE_OBJ_MARKERS):
        return False, "unsafe_objective_blocked"
    return True, "ok"


def _load_planning_context(memory_db, project_id, *, limit=5, max_chars=600):
    """Opt-in helper wrapping experience_memory_bridge.build_planning_context() safely.

    Returns an empty string when memory_db/project_id are omitted or on any error.
    """
    if memory_db is None or not str(project_id or "").strip():
        return ""
    try:
        import experience_memory_bridge as emb
        return str(emb.build_planning_context(memory_db, project_id, limit=limit, max_chars=max_chars) or "").strip()
    except Exception:
        return ""


def _load_research_interests(repo_root: Path) -> str:
    """Load owner-approved research priorities when present."""
    for cand in (
        repo_root / "RESEARCH_INTERESTS_PROFILE.json",
        Path("/home/augustine/DuoAI-ai-research/RESEARCH_INTERESTS_PROFILE.json"),
        _PRODUCTION_STATE_DIR / "RESEARCH_INTERESTS_PROFILE.json",
    ):
        if cand.is_file():
            try:
                return cand.read_text(encoding="utf-8")[:1200].strip()
            except OSError:
                pass
    return ""


def _build_replan_prompt(repo_root: Path, backlog: dict, receipts_dir: Path, *, memory_db=None, project_id=None):
    done = [f"- {o.get('id')} ({o.get('status')})" for o in backlog.get("objectives", [])[-12:]]
    latest_receipt = ""
    if backlog.get("objectives"):
        last_id = backlog["objectives"][-1].get("id")
        rp = receipts_dir / f"{last_id}.md"
        if rp.is_file():
            latest_receipt = rp.read_text(encoding="utf-8")[:1000]
    interests_excerpt = _load_research_interests(repo_root)
    interests_section = f"\nAPPROVED_RESEARCH_PRIORITIES:\n{interests_excerpt}\n" if interests_excerpt else ""
    memory_ctx = _load_planning_context(memory_db, project_id)
    memory_section = f"\n{memory_ctx}\n" if memory_ctx else ""
    return (
        f"You are DuoAI's goal-driven replanner (read-only research mode on {repo_root.resolve()}).\n"
        "Production deployments, restarts, DB mutations, and secret access are FORBIDDEN.\n"
        "PRIORITIZE external scientific research aligned with APPROVED_RESEARCH_PRIORITIES "
        "(e.g. emerging RL/DRL, robot learning, crowd navigation, GNN/GatedGCN/attention, world models, "
        "ROS 2/Nav2, SLAM, VLA, Sim-to-Real, open-world AI innovation).\n"
        "Do NOT propose internal DuoAI engineering/refactoring/maintenance tasks (auto-fix-*, auto-harden-*, etc.) "
        "unless addressing an active, unresolved, consequential production failure.\n"
        "Return has_work=false if no genuinely valuable, non-duplicate research objective exists (never invent filler tasks).\n"
        "Return ONLY valid JSON with keys:\n"
        '{"has_work": true|false, "id": "rli-short-slug", "agent": "agy|codex", "complexity": 1-4, "risk": "low|medium|high", "rationale": "...", "prompt": "...", "notify_on_complete": true|false}\n'
        'IMPORTANT: "prompt" MUST be concise and strictly between 40 and 1200 characters.\n'
        f"{interests_section}\n"
        f"COMPLETED/EXISTING OBJECTIVES:\n" + ("\n".join(done) or "(none)") + "\n\n"
        f"LATEST RECEIPT:\n{latest_receipt}\n"
        f"{memory_section}"
    )


def _can_accelerate_empty_replan(
    repo_root: Path,
    backlog: dict,
    state: dict,
    *,
    enable_replan: bool,
    max_replans_per_day: int,
) -> bool:
    """Permit 900s empty-backlog surplus wake ONLY when replanning is actually eligible."""
    if not enable_replan or state.get("paused"):
        return False
    today = datetime.date.today().isoformat()
    replans = state.get("replans", [])
    today_count = sum(1 for r in replans if r.get("day") == today)
    if today_count >= int(max_replans_per_day):
        return False
    fp = _context_fingerprint(repo_root, backlog, state)
    if state.get("last_no_work_fp") == fp:
        return False
    fp_rejects = sum(
        1 for r in replans
        if r.get("day") == today and r.get("fp") == fp and str(r.get("outcome") or "").startswith("rejected:")
    )
    return fp_rejects < 2


def _try_replan(
    repo_root: Path,
    backlog: dict,
    state: dict,
    receipts_dir: Path,
    agent_runner,
    max_replans_per_day=MAX_REPLANS_PER_DAY,
    *,
    memory_db=None,
    project_id=None,
    available_providers=None,
):
    today = datetime.date.today().isoformat()
    replans = state.setdefault("replans", [])
    today_count = sum(1 for r in replans if r.get("day") == today)
    if today_count >= max_replans_per_day:
        return None, "replan_daily_budget_reached"

    fp = _context_fingerprint(repo_root, backlog, state)
    if state.get("last_no_work_fp") == fp or any(
        r.get("fp") == fp and (str(r.get("outcome", "")).startswith("rejected:")
                               or r.get("outcome") == "replan_invalid_json")
        for r in replans
    ):
        return None, "dormant_no_new_signal"

    candidates = list(available_providers) if available_providers is not None else ["agy", "codex"]
    if not candidates:
        return None, "deferred_quota"
    prompt = _build_replan_prompt(repo_root, backlog, receipts_dir, memory_db=memory_db, project_id=project_id)
    rc, out, err = 1, "", ""
    chosen_provider = None
    for cand in candidates:
        rc, out, err = agent_runner(cand, prompt, repo_root, 90)
        if rc == 0 and not _is_tool_blocked(out, err):
            chosen_provider = cand
            break
    if chosen_provider is None:
        if rc == 75 and err.startswith("quota_admission:"):
            return None, "deferred_quota"
        replans.append({"day": today, "fp": fp, "ts": round(time.time(), 2), "outcome": "replan_failed", "rc": rc})
        return None, "replan_agent_failed"

    parsed = _extract_json_obj(out)
    if not parsed:
        replans.append({"day": today, "fp": fp, "ts": round(time.time(), 2), "outcome": "replan_invalid_json"})
        return None, "replan_invalid_json"

    if not parsed.get("has_work"):
        state["last_no_work_fp"] = fp
        replans.append({"day": today, "fp": fp, "ts": round(time.time(), 2), "outcome": "no_work", "reason": str(parsed.get("rationale", ""))[:200]})
        return None, "dormant_no_meaningful_work"

    existing_ids = {str(o.get("id")).casefold() for o in backlog.get("objectives", [])}
    ok_safe, safe_reason = _is_safe_generated_objective(parsed, existing_ids)
    if not ok_safe:
        replans.append({"day": today, "fp": fp, "ts": round(time.time(), 2), "outcome": f"rejected:{safe_reason}"})
        return None, f"replan_rejected:{safe_reason}"

    rep_complexity = parsed.get("complexity", 2)
    try:
        rep_complexity = max(1, min(4, int(rep_complexity)))
    except (TypeError, ValueError):
        rep_complexity = 2
    rep_risk = str(parsed.get("risk") or "low").strip().lower()
    if rep_risk not in ("low", "medium", "high"):
        rep_risk = "low"
    new_obj = {
        "id": str(parsed["id"]).strip(),
        "status": "pending",
        "agent": "agy" if parsed.get("agent") not in ("agy", "codex") else parsed["agent"],
        "complexity": rep_complexity,
        "risk": rep_risk,
        "timeout_s": 120,
        "notify_on_complete": bool(parsed.get("notify_on_complete", True)),
        "source": "autonomous_replanner",
        "rationale": str(parsed.get("rationale", ""))[:300],
        "prompt": str(parsed["prompt"]).strip(),
    }
    backlog.setdefault("objectives", []).append(new_obj)
    state.pop("last_no_work_fp", None)
    replans.append({"day": today, "fp": fp, "ts": round(time.time(), 2), "outcome": "enqueued", "objective_id": new_obj["id"]})
    return new_obj, "replanned"


def _open_memory_db(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=10.0)
    con.row_factory = sqlite3.Row
    emb.init_schema(con)
    return con


_ALLOWED_DET_BINS = frozenset({"git", "pytest", "python", "python3"})
_ALLOWED_GIT_SUB = frozenset({"status", "log", "diff", "rev-parse"})


def _is_safe_deterministic_cmd(cmd):
    """Allowlist deterministic commands strictly to read-only git inspection and unittest/pytest."""
    if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
        return False, "invalid_argv"
    exe = Path(cmd[0]).name
    if exe not in _ALLOWED_DET_BINS:
        return False, f"disallowed_binary:{exe}"
    if exe == "git":
        if len(cmd) < 2 or cmd[1] not in _ALLOWED_GIT_SUB:
            return False, "disallowed_git_subcommand"
        return True, "ok"
    if exe == "pytest":
        return True, "ok"
    if exe in ("python", "python3"):
        if len(cmd) >= 3 and cmd[1] == "-m" and cmd[2] in ("unittest", "pytest", "py_compile"):
            return True, "ok"
        return False, "python_only_allows_unittest_pytest_py_compile"
    return False, "disallowed_command"


def _ctl_lock_path(lock_path: Path):
    return lock_path.with_name(lock_path.stem + "_ctl.lock")


@contextlib.contextmanager
def _ctl_lock(lock_path: Path, mode=fcntl.LOCK_EX):
    ctl = _ctl_lock_path(lock_path)
    ctl.parent.mkdir(parents=True, exist_ok=True)
    with open(ctl, "a+") as cf:
        fcntl.flock(cf.fileno(), mode)
        yield cf


def _merge_backlog_with_objective(fresh_backlog: dict, obj: dict):
    """Merge a completed/updated objective into fresh backlog without clobbering external cancels or additions."""
    merged = dict(fresh_backlog) if isinstance(fresh_backlog, dict) else {}
    objectives = [dict(o) for o in merged.get("objectives", []) if isinstance(o, dict)]
    obj_id = obj.get("id")
    found = False
    for i, existing in enumerate(objectives):
        if existing.get("id") == obj_id:
            updated = dict(existing)
            was_canceled = existing.get("status") == "canceled"
            if not was_canceled and "status" in obj:
                updated["status"] = obj["status"]
            for key in ("attempts", "last_session_id", "updated_at"):
                if key in obj:
                    updated[key] = obj[key]
            objectives[i] = updated
            found = True
            break
    if not found:
        objectives.append(dict(obj))
    merged["objectives"] = objectives
    return merged


def _merge_state_with_receipt(fresh_state: dict, receipt: dict, head_before: str, finished_at: float):
    """Merge tick receipt into fresh state while preserving external pause and other fields."""
    merged = dict(fresh_state) if isinstance(fresh_state, dict) else {}
    merged["paused"] = bool(merged.get("paused", False))
    sessions = list(merged.get("sessions", []))
    sessions.append(receipt)
    merged["sessions"] = sessions
    merged["last_head"] = head_before
    merged["last_tick_at"] = finished_at
    return merged


def _merge_replan_updates(
    fresh_state: dict,
    fresh_backlog: dict,
    *,
    new_obj,
    new_replans: list,
    no_work_fp,
):
    """Merge replanner outputs into fresh state/backlog without clobbering external pause/cancel mutations."""
    merged_state = dict(fresh_state) if isinstance(fresh_state, dict) else {}
    merged_state["paused"] = bool(merged_state.get("paused", False))
    replans = list(merged_state.get("replans", []))
    replans.extend(new_replans)
    merged_state["replans"] = replans
    if new_obj is not None:
        merged_state.pop("last_no_work_fp", None)
    elif no_work_fp is not None:
        merged_state["last_no_work_fp"] = no_work_fp

    merged_backlog = dict(fresh_backlog) if isinstance(fresh_backlog, dict) else {}
    objectives = list(merged_backlog.get("objectives", []))
    if new_obj is not None and not any(str(o.get("id")).casefold() == str(new_obj.get("id")).casefold() for o in objectives):
        objectives.append(dict(new_obj))
    merged_backlog["objectives"] = objectives
    return merged_state, merged_backlog


def _parse_semantic_review(text: str):
    """Strictly validate structured peer-review JSON (exact bool agrees, non-empty summary/disagreement)."""
    parsed = _extract_json_obj(text)
    if not parsed:
        return {"agrees": None, "disagreement": "", "summary": "", "valid": False}
    agrees = parsed.get("agrees")
    if type(agrees) is not bool:
        return {"agrees": None, "disagreement": "", "summary": "", "valid": False}
    summary = str(parsed.get("summary") or "").strip()[:400]
    disagreement = str(parsed.get("disagreement") or "").strip()[:300]
    if not summary:
        return {"agrees": None, "disagreement": "", "summary": "", "valid": False}
    if agrees is False and not disagreement:
        return {"agrees": None, "disagreement": "", "summary": summary, "valid": False}
    return {"agrees": agrees, "disagreement": disagreement, "summary": summary, "valid": True}


def _check_interrupted(state_path: Path, backlog_path: Path, obj_id: str, ctl_lock_or_lock_path: Path):
    with open(ctl_lock_or_lock_path, "a+") as cf:
        fcntl.flock(cf.fileno(), fcntl.LOCK_SH)
        st = _read_json(state_path, {"paused": False})
        if st.get("paused"):
            return "PAUSED"
        bl = _read_json(backlog_path, {"objectives": []})
        for o in bl.get("objectives", []):
            if o.get("id") == obj_id and o.get("status") == "canceled":
                return "CANCELED"
    return None


def _execute_with_org(obj, prompt, repo_root, agent_runner, lease_store, *, available_providers, interrupt_fn=None):
    """Execute an objective according to the organization chosen by adaptive_swarm.choose_organization()."""
    org = sw.choose_organization(
        deterministic_capable=bool(obj.get("deterministic_capable", False)),
        complexity=int(obj.get("complexity", 2)),
        risk=str(obj.get("risk", "low")),
        ambiguous=bool(obj.get("ambiguous", False)),
        disputed=bool(obj.get("disputed", False)),
        multi_domain=bool(obj.get("multi_domain", False)),
        available_providers=len(available_providers),
    )
    primary = obj.get("agent") or (available_providers[0] if available_providers else "agy")
    timeout_s = int(obj.get("timeout_s", 120))
    mode = org["mode"]
    trace = {"organization": org, "leases": [], "failover": None, "peer_review": None, "objective_verified": False}

    if mode == "waiting_for_providers":
        return 75, "", "no_model_providers_available", "WAITING_FOR_PROVIDERS", trace

    if mode == "deterministic" and isinstance(obj.get("command"), list) and obj["command"]:
        ok_cmd, cmd_reason = _is_safe_deterministic_cmd(obj["command"])
        if not ok_cmd:
            return 126, "", cmd_reason, "BLOCKED_UNAUTHORIZED_COMMAND", trace
        try:
            det_pol = _build_isolation_policy(repo_root, readonly=True)
            det_env = dict(os.environ)
            det_env["PYTHONDONTWRITEBYTECODE"] = "1"
            if len(obj["command"]) >= 3 and obj["command"][2] == "py_compile":
                scratch_pycache = tempfile.mkdtemp(prefix="duo_pycache_")
                det_env["PYTHONPYCACHEPREFIX"] = scratch_pycache
                det_pol = ei.build_research_policy(
                    repo_root,
                    protected_state_dirs=(DEFAULT_STATE_DIR, _PRODUCTION_STATE_DIR),
                    writable_scratch_dirs=(scratch_pycache,),
                    require_os_isolation=det_pol.require_os_isolation,
                )
            else:
                scratch_pycache = None
            try:
                proc = ei.run_isolated(obj["command"], det_pol, cwd=str(repo_root), env=det_env, timeout=timeout_s)
            finally:
                if scratch_pycache:
                    shutil.rmtree(scratch_pycache, ignore_errors=True)
            out_s = (proc.stdout or "").strip()
            err_s = (proc.stderr or "").strip()
            trace["deterministic_command"] = obj["command"]
            trace["isolation_enforced"] = det_pol.require_os_isolation
            trace["objective_verified"] = proc.returncode == 0
            return proc.returncode, out_s, err_s, ("COMPLETED" if proc.returncode == 0 else "FAILED"), trace
        except Exception as exc:
            return 1, "", str(exc), "FAILED", trace

    def _other_providers(curr):
        return [p for p in ("agy", "codex") if p != curr and p in available_providers]

    failed_providers = set()
    l_primary = lease_store.spawn(role="executor", provider=primary)
    trace["leases"].append(l_primary.agent_id)
    try:
        if mode == "delegation" and _other_providers(primary):
            planner = _other_providers(primary)[0]
            l_plan = lease_store.spawn(role="planner", provider=planner, parent_id=l_primary.agent_id)
            trace["leases"].append(l_plan.agent_id)
            try:
                prc, pout, perr = agent_runner(planner, f"Create a concise 3-step execution plan for:\n{prompt}", repo_root, min(60, timeout_s))
                if prc == 0 and not _is_tool_blocked(pout, perr) and pout:
                    prompt = f"Delegated plan ({planner}):\n{pout[:1000]}\n\nExecute:\n{prompt}"
                    trace["delegated_plan"] = {"provider": planner, "len": len(pout)}
            finally:
                lease_store.retire(l_plan.agent_id)

        if interrupt_fn and interrupt_fn():
            return 130, "", "interrupted", interrupt_fn(), trace

        rc, out, err = agent_runner(primary, prompt, repo_root, timeout_s)
        blocked = _is_tool_blocked(out, err)
        if (blocked or rc != 0) and _other_providers(primary) and obj.get("require_provider") is not True:
            if interrupt_fn and interrupt_fn():
                return 130, "", "interrupted", interrupt_fn(), trace
            failed_providers.add(primary)
            fallback = _other_providers(primary)[0]
            l_fb = lease_store.spawn(role="failover_executor", provider=fallback, parent_id=l_primary.agent_id)
            trace["leases"].append(l_fb.agent_id)
            trace["failover"] = {"from": primary, "to": fallback, "reason": "tool_blocked" if blocked else f"rc_{rc}"}
            try:
                rc, out, err = agent_runner(fallback, prompt, repo_root, timeout_s)
                blocked = _is_tool_blocked(out, err)
                primary = fallback
            finally:
                lease_store.retire(l_fb.agent_id)

        if rc == 75 and err.startswith("quota_admission:"):
            return rc, out, err, "WAITING_FOR_PROVIDERS", trace
        if blocked:
            return rc, out, err, "BLOCKED_TOOL_ACCESS", trace
        if rc != 0 or not out:
            return rc, out, err, "FAILED", trace

        if obj.get("goal_eval") is True or os.environ.get("DUO_ENABLE_GOAL_EVAL") == "1":
            tracker = ge.ProgressTracker(
                max_attempts=int(obj.get("goal_max_attempts", 3)),
                max_budget_s=float(obj.get("goal_max_budget_s", max(timeout_s * 3, 180))),
                max_no_progress_streak=int(obj.get("goal_max_no_progress", 2)),
            )
            criteria = ge.derive_criteria(obj)
            goal_loop_start = time.time()
            goal_eval = None
            while True:
                rev_cands = [p for p in _other_providers(primary) if p not in failed_providers]
                eval_prov = rev_cands[0] if rev_cands else primary
                l_ge = lease_store.spawn(role="goal_evaluator", provider=eval_prov, parent_id=l_primary.agent_id)
                trace["leases"].append(l_ge.agent_id)
                try:
                    goal_eval = ge.evaluate_goal(
                        obj,
                        out,
                        exit_code=rc,
                        stderr_text=err,
                        criteria=criteria,
                        eval_runner=agent_runner,
                        evaluator_provider=eval_prov,
                        executor_provider=primary,
                        repo_root=repo_root,
                        timeout_s=min(90, timeout_s),
                    )
                finally:
                    lease_store.retire(l_ge.agent_id)
                tracker.record(goal_eval, duration_s=time.time() - goal_loop_start)
                goal_loop_start = time.time()
                action, action_reason = tracker.decide_next_action(goal_eval)
                trace["goal_evaluation"] = goal_eval
                trace["goal_progress_history"] = list(tracker.history)
                trace["goal_action"] = {"action": action, "reason": action_reason}
                if action == "accept":
                    if goal_eval["stage"] == "VERIFIED_OUTCOME" and goal_eval.get("deterministic_verified") is True:
                        trace["objective_verified"] = True
                        return rc, out, err, "COMPLETED", trace
                    if goal_eval["stage"] == "INDEPENDENTLY_REVIEWED":
                        # Cross-provider review is NOT objective verification (reward=0.25, objective_verified=False).
                        return rc, out, err, "COMPLETED_PEER_AGREED", trace
                    return rc, out, err, "COMPLETED_UNREVIEWED", trace
                if action == "escalate_blocked":
                    return rc, out, err, "DISPUTED", trace
                if interrupt_fn and interrupt_fn():
                    return 130, out, "interrupted", interrupt_fn(), trace
                gaps_txt = "\n".join(f"- {g}" for g in (goal_eval.get("unresolved_requirements") or [])[:6])
                if action == "delegate" and rev_cands:
                    cont_prompt = (
                        f"Delegated recovery for unmet objective '{obj.get('id')}' "
                        f"(stage={goal_eval['stage']}).\nUnresolved requirements:\n{gaps_txt}\n\n"
                        f"Previous attempt excerpt:\n{out[:1200]}\n\nOriginal task:\n{prompt}"
                    )
                    target_prov = rev_cands[0]
                elif action == "replan":
                    cont_prompt = (
                        f"The previous approach stalled at stage={goal_eval['stage']} without completing the objective. "
                        f"Shift strategy and directly fulfill ALL unresolved requirements:\n{gaps_txt}\n\n"
                        f"Previous attempt excerpt:\n{out[:1200]}\n\nOriginal task:\n{prompt}"
                    )
                    target_prov = primary
                else:
                    cont_prompt = (
                        f"Your previous output was evaluated as {goal_eval['stage']} (NOT complete). "
                        f"Do NOT return only a plan or summary. Fulfill these unresolved requirements directly:\n{gaps_txt}\n\n"
                        f"Previous attempt excerpt:\n{out[:1200]}\n\nOriginal task:\n{prompt}"
                    )
                    target_prov = primary
                rc, out, err = agent_runner(target_prov, cont_prompt, repo_root, timeout_s)
                if rc == 75 and err.startswith("quota_admission:"):
                    return rc, out, err, "WAITING_FOR_PROVIDERS", trace
                if _is_tool_blocked(out, err):
                    return rc, out, err, "BLOCKED_TOOL_ACCESS", trace
                if rc != 0 or not out:
                    return rc, out, err, "FAILED", trace

        if mode in ("peer_review", "swarm"):
            # Exclude both current primary AND providers that already failed/blocked in this run!
            rev_cands = [p for p in _other_providers(primary) if p not in failed_providers]
            if not rev_cands:
                trace["peer_review"] = {"provider": None, "verdict": None, "error": "no_independent_reviewer_after_failover"}
                return rc, out, err, "COMPLETED_UNREVIEWED", trace
            if interrupt_fn and interrupt_fn():
                return 130, "", "interrupted", interrupt_fn(), trace
            reviewer = rev_cands[0]
            l_rev = lease_store.spawn(role="independent_reviewer", provider=reviewer, parent_id=l_primary.agent_id)
            trace["leases"].append(l_rev.agent_id)
            try:
                def _run_review(text_to_review):
                    rev_prompt = (
                        f"Independently critique this {primary} output for objective '{obj.get('id')}':\n"
                        f"{text_to_review[:1600]}\n\n"
                        "Return ONLY valid JSON: "
                        '{"agrees": true|false, "disagreement": "concrete disagreement if any", "summary": "1-2 sentence critique"}'
                    )
                    r_rc, r_out, r_err = agent_runner(reviewer, rev_prompt, repo_root, min(90, timeout_s))
                    if r_rc == 0 and not _is_tool_blocked(r_out, r_err):
                        return _parse_semantic_review(r_out), r_rc, r_out[:500]
                    return None, r_rc, ""

                verdict, r_rc, r_tail = _run_review(out)
                if verdict is None:
                    trace["peer_review"] = {"provider": reviewer, "rc": r_rc, "verdict": None, "error": "reviewer_unavailable"}
                    return rc, out, err, "COMPLETED_UNREVIEWED", trace
                trace["peer_review"] = {"provider": reviewer, "rc": r_rc, "verdict": verdict, "raw_tail": r_tail}
                if not verdict.get("valid"):
                    return rc, out, err, "COMPLETED_UNREVIEWED", trace
                if verdict["agrees"] is False:
                    if mode == "swarm":
                        if interrupt_fn and interrupt_fn():
                            return 130, "", "interrupted", interrupt_fn(), trace
                        revise_prompt = (
                            f"Address this peer disagreement:\n{verdict['disagreement']}\n\n"
                            f"Original output:\n{out[:1200]}\n\nProvide a revised evidence-grounded answer."
                        )
                        rv_rc, rv_out, rv_err = agent_runner(primary, revise_prompt, repo_root, min(90, timeout_s))
                        if rv_rc == 0 and not _is_tool_blocked(rv_out, rv_err) and rv_out:
                            out = rv_out
                            trace["swarm_revision"] = {"provider": primary, "rc": rv_rc}
                            # Re-verify revised output with independent reviewer!
                            v2, r2_rc, r2_tail = _run_review(out)
                            trace["peer_review_after_revision"] = {"provider": reviewer, "rc": r2_rc, "verdict": v2, "raw_tail": r2_tail}
                            if v2 and v2.get("valid") and v2["agrees"] is True:
                                return rc, out, err, "COMPLETED_PEER_AGREED", trace
                    return rc, out, err, "DISPUTED", trace
                return rc, out, err, "COMPLETED_PEER_AGREED", trace
            finally:
                lease_store.retire(l_rev.agent_id)

        return rc, out, err, "COMPLETED", trace
    finally:
        lease_store.retire(l_primary.agent_id)


def _default_quota_provider():
    try:
        import orchestrator16 as orch
        return orch.quota_status(force=True)
    except Exception:
        return None


def tick(
    *,
    repo_root: Path = DEFAULT_ROOT,
    state_path: Path = DEFAULT_STATE,
    backlog_path: Path = DEFAULT_BACKLOG,
    lock_path: Path = DEFAULT_LOCK,
    receipts_dir: Path = DEFAULT_RECEIPTS,
    memory_db_path: Path = DEFAULT_MEMORY_DB,
    quota_ledger_path: Path = DEFAULT_QUOTA_LEDGER,
    agent_runner=_run_agent,
    notify_fn=_notify_discord,
    check_git=True,
    enable_replan=True,
    max_replans_per_day=MAX_REPLANS_PER_DAY,
    memory_db=None,
    project_id=None,
    available_providers=None,
    quota_provider=None,
    owner_active=None,
    now_ts=None,
    cli_leases_dir=None,
):
    if _dry_run_mode():
        return {"status": "dry_run", "llm_invoked": False}
    isolated = _isolated_mode()
    if isolated:
        if memory_db is not None:
            return {"status": "blocked_isolation", "reason": "external_memory_connection", "llm_invoked": False}
        why = _isolated_preflight(repo_root, (state_path, backlog_path, lock_path,
            _ctl_lock_path(lock_path), receipts_dir, memory_db_path, quota_ledger_path))
        if why:
            return {"status": "blocked_isolation", "reason": why, "llm_invoked": False}
        # Git fetch would mutate the common Git directory of a linked worktree.
        check_git = False
        sink_ok, sink_err = _validated_notify_sink(DEFAULT_STATE_DIR)
        if sink_err:
            return {"status": "blocked_isolation", "reason": sink_err, "llm_invoked": False}
        if sink_ok is not None:
            notify_fn = lambda *a: _notify_discord(*a, repo_root=repo_root)
        else:
            notify_fn = lambda *a: {"ok": False, "suppressed": "isolated"}
    else:
        live_pin_err = _check_repo_pin(repo_root, required=False)
        if live_pin_err:
            return {"status": "blocked_repo_pin", "reason": live_pin_err, "llm_invoked": False}
        if notify_fn is _notify_discord:
            notify_fn = lambda *a: _notify_discord(*a, repo_root=repo_root)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    receipts_dir.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+") as lf:
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "skipped_locked", "llm_invoked": False}

        # Optional lifecycle replenishment from approved research backlog via shared autodev_ctl.lock.
        research_import_error = None
        rbl_env = os.environ.get("DUO_AUTODEV_RESEARCH_BACKLOG", "").strip()
        if rbl_env and Path(rbl_env).is_file():
            try:
                import research_backlog_adapter as _rba
                _rba.adapt_research_backlog(
                    rbl_env,
                    backlog_path,
                    worker_lock_path=lock_path,
                    max_new=int(os.environ.get("DUO_AUTODEV_RESEARCH_MAX_NEW", "2")),
                )
            except Exception as _imp_exc:
                research_import_error = f"{type(_imp_exc).__name__}:{str(_imp_exc)[:160]}"

        with _ctl_lock(lock_path, fcntl.LOCK_SH):
            state = _read_json(state_path, {"paused": False, "sessions": [], "last_head": None})
            backlog = _read_json(backlog_path, {"objectives": []})
        if state.get("paused"):
            return {"status": "dormant_paused", "llm_invoked": False}

        pending = [o for o in backlog.get("objectives", []) if o.get("status") == "pending"]

        ok_res, res_reason = _check_host_headroom()
        real_runner = agent_runner is _run_agent
        enforce_quota = quota_provider is not None or available_providers is None or real_runner
        if owner_active is None:
            eff_owner_active, owner_reason = qs.detect_owner_active() if available_providers is None or real_runner else (False, "test_default")
        else:
            eff_owner_active, owner_reason = bool(owner_active), "explicit"
        quota_source = quota_provider if quota_provider is not None else _default_quota_provider
        def observe_quota():
            try:
                return quota_source() if callable(quota_source) else quota_source
            except Exception:
                return None
        q_raw = observe_quota() if enforce_quota else None

        decision = qs.recommend_schedule(
            q_raw,
            backlog.get("objectives", []),
            now_ts=now_ts,
            host_ok=ok_res,
            host_reason=res_reason,
            owner_active=eff_owner_active,
        )
        decision["owner_reason"] = owner_reason
        qs.update_ledger(quota_ledger_path, decision, now_ts=now_ts)

        if not ok_res:
            return {"status": "paused_resource_limit", "reason": res_reason, "llm_invoked": False, "schedule": decision}

        if enforce_quota and pending and decision["action"] in ("defer_quota", "defer_quota_unknown", "defer_owner"):
            st_map = {
                "defer_quota": "deferred_quota",
                "defer_quota_unknown": "deferred_quota_unknown",
                "defer_owner": "deferred_owner_reserve",
            }
            return {
                "status": st_map[decision["action"]],
                "reason": decision["idle_reason"],
                "llm_invoked": False,
                "schedule": decision,
            }

        if check_git:
            _fetch_origin(repo_root)

        proj_key = project_id or DEFAULT_PROJECT_ID
        own_mem_db = memory_db is None
        mem_con = _open_memory_db(memory_db_path) if own_mem_db else memory_db

        if available_providers is None:
            live_providers = [p for p in ("agy", "codex") if shutil.which(p)]
        else:
            live_providers = [p for p in available_providers if not real_runner or shutil.which(p)]

        # Authoritative admission gate: whenever quota enforcement is active (live mode or
        # explicit quota_provider), ALWAYS intersect with quota-eligible providers!
        if enforce_quota:
            eligible_set = set(decision.get("eligible_providers") or [])
            live_providers = [p for p in live_providers if p in eligible_set]

        # The same gate wraps every actual call, including replan, failover and reviews.
        # The shared CLI flock also arbitrates with dispatch17 on the live host.
        # Estimated reservations are conservative within a tick, not exact provider consumption.
        raw_runner = agent_runner
        admissions = []
        spent_estimate = {}
        call_cost = qs._estimate_task_cost_pct(qs.rank_objectives(pending)[0] if pending else None)
        lease_dir = Path(cli_leases_dir) if cli_leases_dir else (DEFAULT_CLI_LEASES if available_providers is None or real_runner else lock_path.parent / "controlled-cli-leases")

        def admitted_runner(provider, prompt, root, timeout_s):
            if not enforce_quota:
                return raw_runner(provider, prompt, root, timeout_s)
            def deny(reason):
                admissions.append({"provider": provider, "admitted": False, "reason": reason})
                return 75, "", "quota_admission:" + reason
            if provider not in live_providers:
                return deny("not_eligible")
            if _read_json(state_path, {}).get("paused"):
                return deny("paused")
            try:
                lease_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                with (lease_dir / provider).open("a") as lease:
                    try:
                        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return deny("provider_busy")
                    # Do not reacquire quota while an owner can simultaneously claim this provider.
                    active = eff_owner_active
                    if owner_active is None and (available_providers is None or real_runner):
                        active, _ = qs.detect_owner_active(ignore_lease=provider)
                    current = qs.parse_quota_snapshot(observe_quota(), now_ts=now_ts)
                    assessed = qs.assess_provider_capacity(
                        current.get(provider, {}), owner_active=active,
                        required_margin_pct=call_cost + spent_estimate.get(provider, 0.0))
                    if not assessed["eligible"]:
                        return deny(assessed["eligibility_reason"])
                    spent_estimate[provider] = spent_estimate.get(provider, 0.0) + call_cost
                    admissions.append({"provider": provider, "admitted": True, "estimated_cost_pct": call_cost})
                    if raw_runner is _run_agent:
                        return raw_runner(provider, prompt, root, timeout_s, lease_fd=lease.fileno())
                    return raw_runner(provider, prompt, root, timeout_s)
            except OSError:
                return deny("lease_unavailable")

        if enforce_quota:
            agent_runner = admitted_runner
        replanned_info = None
        if not pending:
            if not enable_replan:
                if own_mem_db:
                    mem_con.close()
                return {"status": "dormant_no_pending_work", "llm_invoked": False, "schedule": decision}
            if enforce_quota and not live_providers:
                if own_mem_db:
                    mem_con.close()
                return {
                    "status": "deferred_quota" if decision.get("quota_known") else "deferred_quota_unknown",
                    "reason": decision.get("idle_reason") or "no_eligible_providers_for_replan",
                    "llm_invoked": False,
                    "schedule": decision,
                }
            replan_count_before = len(state.get("replans", []))
            no_work_fp_before = state.get("last_no_work_fp")
            eff_max_replans = qs.effective_max_replans_per_day(decision, base_cap=max_replans_per_day)
            new_obj, rep_status = _try_replan(
                repo_root,
                backlog,
                state,
                receipts_dir,
                agent_runner,
                max_replans_per_day=eff_max_replans,
                memory_db=mem_con,
                project_id=proj_key,
                available_providers=live_providers,
            )
            new_replans = list(state.get("replans", []))[replan_count_before:]
            new_no_work_fp = state.get("last_no_work_fp") if state.get("last_no_work_fp") != no_work_fp_before else None
            with _ctl_lock(lock_path, fcntl.LOCK_EX):
                fresh_state = _read_json(state_path, {"paused": False, "sessions": [], "last_head": None})
                fresh_backlog = _read_json(backlog_path, {"objectives": []})
                # A concurrent authorized import can reserve an ID while the model is planning.
                # Never execute the discarded model proposal under that objective's identity.
                if new_obj is not None and any(
                    str(o.get("id")).casefold() == str(new_obj["id"]).casefold()
                    for o in fresh_backlog.get("objectives", [])
                ):
                    new_obj = None
                    rep_status = "replan_concurrent_id_conflict"
                    new_replans[-1]["outcome"] = rep_status
                merged_state, merged_backlog = _merge_replan_updates(
                    fresh_state,
                    fresh_backlog,
                    new_obj=new_obj,
                    new_replans=new_replans,
                    no_work_fp=new_no_work_fp,
                )
                _write_json(backlog_path, merged_backlog)
                _write_json(state_path, merged_state)
            state, backlog = merged_state, merged_backlog
            if new_obj is None:
                if own_mem_db:
                    mem_con.close()
                return {"status": rep_status, "llm_invoked": any(a["admitted"] for a in admissions) if enforce_quota else rep_status not in ("dormant_no_new_signal", "replan_daily_budget_reached", "deferred_quota"), "quota_admissions": admissions, "schedule": decision}
            if state.get("paused"):
                if own_mem_db:
                    mem_con.close()
                return {"status": "dormant_paused", "llm_invoked": True, "replanned_objective": new_obj["id"]}
            pending = [new_obj]
            call_cost = qs._estimate_task_cost_pct(new_obj)
            replanned_info = new_obj["id"]

        # When quota telemetry is enforced, prioritize strictly by owner-approved tiers
        # and ensure the selected primary provider is ALWAYS eligible (never run an ineligible provider!).
        if enforce_quota and decision.get("quota_known"):
            ranked_pending = qs.rank_objectives(pending)
            obj = dict(ranked_pending[0]) if ranked_pending else dict(pending[0])
            pref = str(obj.get("agent") or "").strip().lower()
            if pref and pref not in live_providers:
                if obj.get("require_provider") is True or not live_providers:
                    if own_mem_db:
                        mem_con.close()
                    return {
                        "status": "deferred_quota",
                        "reason": f"preferred_provider_ineligible:{pref}",
                        "llm_invoked": False,
                        "schedule": decision,
                    }
                selected = decision.get("selected_provider")
                obj["agent"] = selected if selected in live_providers else live_providers[0]
            elif not pref and decision.get("selected_provider") in live_providers:
                obj["agent"] = decision["selected_provider"]
        else:
            obj = pending[0]
        obj_id = obj["id"]
        # Validate objective ID and dependency receipt paths in BOTH live and isolated modes.
        for ident in (obj_id, obj.get("depends_on")):
            if ident is None:
                continue
            _rp_chk, _rp_err = _safe_receipt_path(receipts_dir, ident)
            if _rp_err:
                if own_mem_db:
                    mem_con.close()
                return {
                    "status": "blocked_isolation" if isolated else "blocked_invalid_receipt_path",
                    "reason": _rp_err,
                    "objective_id": str(ident),
                    "llm_invoked": False,
                }
        agent = obj.get("agent", "agy")
        prompt = obj["prompt"]
        # Coordinate shared task ownership so interactive AGY & scheduled autodev never duplicate work
        sc.recover_stale_claims(db_path=memory_db_path)
        claimed_ok, claim_reason = sc.claim_objective(
            obj_id,
            owner="autodev-worker",
            worktree=str(repo_root),
            branch=_git_branch(repo_root),
            base_sha=_git_head(repo_root),
            db_path=memory_db_path,
        )
        if not claimed_ok:
            if own_mem_db:
                mem_con.close()
            return {"status": "skipped_claimed_by_other", "objective_id": obj_id, "reason": claim_reason, "llm_invoked": False}
        branch_stale = sc.is_branch_stale(repo_root) if check_git else False
        if obj.get("depends_on"):
            dep_path, dep_err = _safe_receipt_path(receipts_dir, obj["depends_on"])
            if dep_path is not None and not dep_err and dep_path.is_file():
                prior_txt = dep_path.read_text(encoding="utf-8")[:1800]
                prompt = f"Prior session receipt ({obj['depends_on']}):\n{prior_txt}\n\nTask:\n{prompt}"

        prior_lessons = emb.build_planning_context(mem_con, proj_key, limit=4, max_chars=500)
        if prior_lessons:
            prompt = f"{prior_lessons}\n\n{prompt}"

        lease_store = sw.SQLiteAgentLeaseStore(memory_db_path, max_concurrent=3, max_depth=1)
        lease_store.recover_stale()

        session_id = f"autodev-{uuid.uuid4().hex[:12]}"
        started_at = time.time()
        out_md, rp_err = _safe_receipt_path(receipts_dir, obj_id)
        if rp_err:
            sc.release_objective(obj_id, owner="autodev-worker", status="RELEASED", db_path=memory_db_path)
            return {"status": "blocked_invalid_receipt_path", "reason": rp_err, "objective_id": obj_id, "llm_invoked": False}
        head_before = _git_head(repo_root)
        ctl_lock = _ctl_lock_path(lock_path)
        try:
            rc, out, err, outcome, exec_trace = _execute_with_org(
                obj,
                prompt,
                repo_root,
                agent_runner,
                lease_store,
                available_providers=live_providers,
                interrupt_fn=lambda: _check_interrupted(state_path, backlog_path, obj_id, ctl_lock),
            )
        finally:
            sc.release_objective(obj_id, owner="autodev-worker", status="RELEASED", db_path=memory_db_path)
        finished_at = time.time()

        # Independently execute allowlisted verification_cmd when configured on the objective.
        vcmd = obj.get("verification_cmd")
        if (
            not exec_trace.get("objective_verified")
            and outcome in ("COMPLETED", "COMPLETED_PEER_AGREED", "COMPLETED_UNREVIEWED")
            and isinstance(vcmd, list)
            and vcmd
        ):
            ok_vcmd, v_reason = _is_safe_deterministic_cmd(vcmd)
            if ok_vcmd:
                venv = {k: v for k, v in os.environ.items() if not k.startswith("DUO_AUTODEV_") and k != "DUO_NOTIFY_SINK_FILE"}
                venv["PYTHONDONTWRITEBYTECODE"] = "1"
                eng_dir = str(Path(repo_root) / "engine")
                venv["PYTHONPATH"] = f"{eng_dir}:{venv['PYTHONPATH']}" if venv.get("PYTHONPATH") else eng_dir
                try:
                    vpol = _build_isolation_policy(repo_root, readonly=True)
                    vp = ei.run_isolated(vcmd, vpol, cwd=str(repo_root), env=venv, timeout=60)
                    exec_trace["verification_cmd"] = vcmd
                    exec_trace["verification_exit_code"] = vp.returncode
                    exec_trace["verification_isolation_enforced"] = vpol.require_os_isolation
                    exec_trace["objective_verified"] = vp.returncode == 0
                    if vp.returncode == 0 and outcome == "COMPLETED_UNREVIEWED":
                        outcome = "COMPLETED"
                except (OSError, subprocess.SubprocessError, ei.IsolationUnavailableError) as vexc:
                    exec_trace["verification_cmd"] = vcmd
                    exec_trace["verification_error"] = type(vexc).__name__
                    exec_trace["objective_verified"] = False
            else:
                exec_trace["verification_rejected"] = v_reason

        # Objective completion guard (unified contract): never treat bare prose receipts as objectively verified.
        if (
            (obj.get("requires_objective_verification") or obj.get("requires_objective_receipt"))
            and outcome in ("COMPLETED", "COMPLETED_PEER_AGREED")
            and not exec_trace.get("objective_verified")
        ):
            outcome = "COMPLETED_UNREVIEWED"

        if outcome in ("COMPLETED", "COMPLETED_PEER_AGREED", "COMPLETED_UNREVIEWED", "DISPUTED"):
            rev_section = ""
            if exec_trace.get("peer_review"):
                rev_section = f"\n\n## Independent Peer Review\n```json\n{json.dumps(exec_trace['peer_review'], indent=2, ensure_ascii=False)}\n```\n"
            fo_section = ""
            if exec_trace.get("failover"):
                fo_section = f"\n\n> Failover: `{json.dumps(exec_trace['failover'])}`\n"
            out_md.write_text(
                f"# {obj_id} ({session_id}, mode={exec_trace['organization']['mode']}, outcome={outcome}, agent={agent}){fo_section}\n\n{out}{rev_section}\n",
                encoding="utf-8",
            )
            obj["status"] = (
                "completed" if outcome in ("COMPLETED", "COMPLETED_PEER_AGREED")
                else ("needs_review" if outcome == "DISPUTED" else "completed_unreviewed")
            )
        elif outcome in ("WAITING_FOR_PROVIDERS", "PAUSED", "CANCELED"):
            if outcome == "CANCELED":
                obj["status"] = "canceled"
        elif outcome == "BLOCKED_UNAUTHORIZED_COMMAND":
            obj["status"] = "blocked"
        else:
            obj["attempts"] = int(obj.get("attempts", 0)) + 1
            if obj["attempts"] >= int(obj.get("max_attempts", 2)):
                obj["status"] = "blocked"
        obj["last_session_id"] = session_id
        obj["updated_at"] = finished_at

        # Objective reward: 1.0 ONLY for objectively verified outcomes; peer agreement alone is 0.25 (NOT verification!)
        if exec_trace.get("objective_verified"):
            reward = 1.0
        elif outcome == "COMPLETED_PEER_AGREED":
            reward = 0.25
        elif outcome in ("COMPLETED", "COMPLETED_UNREVIEWED"):
            reward = 0.0
        elif outcome == "DISPUTED":
            reward = -0.25
        elif outcome in ("PAUSED", "CANCELED", "WAITING_FOR_PROVIDERS"):
            reward = 0.0
        else:
            reward = -0.5

        # Only record reusable lessons with objective signal (avoid flooding memory with boilerplate execution logs).
        has_reusable_signal = bool(
            exec_trace.get("objective_verified")
            or exec_trace.get("failover")
            or outcome in ("COMPLETED_PEER_AGREED", "DISPUTED", "BLOCKED_TOOL_ACCESS", "BLOCKED_UNAUTHORIZED_COMMAND")
        )
        if has_reusable_signal:
            emb.init_schema(mem_con)
            lesson_summary = (
                f"[{exec_trace['organization']['mode']}] {obj_id} ended {outcome} "
                f"(agent={agent}, dur={round(finished_at - started_at, 1)}s"
                + (f", failover={exec_trace['failover']['from']}->{exec_trace['failover']['to']}" if exec_trace.get("failover") else "")
                + ")."
            )
            mem_con.execute(
                """INSERT OR IGNORE INTO episodic_lessons
                   (project_id, source_task_id, agent_id, execution_policy, outcome_state, reward, lesson_text, provenance_json, created_at)
                   VALUES (?, ?, ?, 'RESEARCH', ?, ?, ?, ?, ?)""",
                (
                    proj_key,
                    session_id,
                    agent,
                    outcome,
                    reward,
                    emb._redact(lesson_summary)[:300],
                    json.dumps({"objective_id": obj_id, "org": exec_trace["organization"], "failover": exec_trace.get("failover")}, sort_keys=True),
                    int(finished_at),
                ),
            )
            mem_con.commit()
        if own_mem_db:
            mem_con.close()

        receipt = {
            "session_id": session_id,
            "organization": exec_trace["organization"],
            "schedule_org_hint": decision.get("organization_hint"),
            "objective_verified": bool(exec_trace.get("objective_verified")),
            "research_import_error": research_import_error,
            "quota_admissions": admissions,
            "leases": exec_trace["leases"],
            "failover": exec_trace["failover"],
            "peer_review": exec_trace["peer_review"],
            "goal_evaluation": exec_trace.get("goal_evaluation"),
            "goal_progress_history": exec_trace.get("goal_progress_history"),
            "goal_action": exec_trace.get("goal_action"),
            "isolation_enforced": bool(exec_trace.get("isolation_enforced") or exec_trace.get("verification_isolation_enforced")),
            "memory_recalled": bool(prior_lessons),
            "objective_id": obj_id,
            "agent": agent,
            "started_at": round(started_at, 2),
            "finished_at": round(finished_at, 2),
            "duration_s": round(finished_at - started_at, 2),
            "exit_code": rc,
            "outcome": outcome,
            "head_sha": head_before,
            "repo_root": str(repo_root.resolve()),
            "repo_branch": _git_branch(repo_root),
            "receipt_file": str(out_md) if outcome in ("COMPLETED", "COMPLETED_UNREVIEWED", "DISPUTED") else None,
            "stdout_preview": out[:400],
            "stderr_tail": err[-240:] if rc != 0 else "",
        }
        # Re-read and merge under exclusive control lock so external pause/cancel updates are never clobbered
        with _ctl_lock(lock_path, fcntl.LOCK_EX):
            fresh_backlog = _read_json(backlog_path, {"objectives": []})
            fresh_state = _read_json(state_path, {"paused": False, "sessions": [], "last_head": None})
            merged_backlog = _merge_backlog_with_objective(fresh_backlog, obj)
            merged_state = _merge_state_with_receipt(fresh_state, receipt, head_before, finished_at)
            _write_json(backlog_path, merged_backlog)
            _write_json(state_path, merged_state)
        backlog, state = merged_backlog, merged_state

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
                f"Autonomous objective `{obj_id}` blocked after {obj.get('attempts', 1)} attempts.",
            )

        # Refresh quota snapshot post-session when callable (bounded read-only observation)
        post_decision = decision
        if enforce_quota:
            try:
                post_raw = observe_quota()
                allow_accel = _can_accelerate_empty_replan(
                    repo_root,
                    backlog,
                    state,
                    enable_replan=enable_replan,
                    max_replans_per_day=qs.effective_max_replans_per_day(decision, base_cap=max_replans_per_day),
                )
                post_decision = qs.recommend_schedule(
                    post_raw,
                    backlog.get("objectives", []),
                    now_ts=now_ts if now_ts is not None else finished_at,
                    host_ok=True,
                    owner_active=eff_owner_active,
                    allow_replan_accel=allow_accel,
                )
            except Exception:
                post_decision = qs.recommend_schedule(None, backlog.get("objectives", []), now_ts=finished_at, owner_active=True)
        qs.update_ledger(
            quota_ledger_path,
            post_decision,
            session_duration_s=round(finished_at - started_at, 2),
            outcome=outcome,
            objective_verified=bool(exec_trace.get("objective_verified")),
            now_ts=finished_at,
        )
        return {
            "status": outcome.lower(),
            "llm_invoked": any(a["admitted"] for a in admissions) if enforce_quota else exec_trace["organization"]["mode"] != "deterministic",
            "replanned_objective": replanned_info,
            "schedule": decision,
            "receipt": receipt,
        }


def set_paused(paused: bool, state_path: Path = DEFAULT_STATE, lock_path: Path = DEFAULT_LOCK):
    """Non-blocking control update using a separate short-lived control lock (responsive even mid-tick)."""
    with _ctl_lock(lock_path, fcntl.LOCK_EX):
        state = _read_json(state_path, {"paused": False, "sessions": [], "last_head": None})
        state["paused"] = bool(paused)
        _write_json(state_path, state)
        return {"paused": state["paused"]}


def cancel_objective(obj_id: str, backlog_path: Path = DEFAULT_BACKLOG, lock_path: Path = DEFAULT_LOCK):
    """Non-blocking cancellation update using a separate short-lived control lock."""
    with _ctl_lock(lock_path, fcntl.LOCK_EX):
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
    ap.add_argument("--dry-run", action="store_true", help="No mutations or model invocation")
    ap.add_argument("--wake", action="store_true", help="Respect dynamic next_tick_at before running a tick (zero LLM calls when sleeping)")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--pause", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--cancel", default=None)
    args = ap.parse_args()
    if args.dry_run or _dry_run_mode():
        print(json.dumps({"status": "dry_run", "llm_invoked": False,
                          "repo": str(DEFAULT_ROOT.resolve()), "state_dir": str(DEFAULT_STATE_DIR.resolve())}))
        return
    if _isolated_mode():
        why = _isolated_preflight(DEFAULT_ROOT, (DEFAULT_STATE, DEFAULT_BACKLOG,
            DEFAULT_LOCK, _ctl_lock_path(DEFAULT_LOCK), DEFAULT_RECEIPTS,
            DEFAULT_MEMORY_DB, DEFAULT_QUOTA_LEDGER))
        if why:
            print(json.dumps({"status": "blocked_isolation", "reason": why, "llm_invoked": False}))
            return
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
    elif args.wake:
        st = _read_json(DEFAULT_STATE, {"paused": False})
        bl = _read_json(DEFAULT_BACKLOG, {"objectives": []})
        run_now, wake_reason = qs.should_run_now(
            DEFAULT_QUOTA_LEDGER, bl.get("objectives", []), paused=bool(st.get("paused"))
        )
        if not run_now:
            print(json.dumps({"status": "skipped_wake", "reason": wake_reason, "llm_invoked": False}, indent=2))
        else:
            print(json.dumps(tick(), indent=2, ensure_ascii=False))
    elif args.tick:
        print(json.dumps(tick(), indent=2, ensure_ascii=False))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()

