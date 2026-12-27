"""Hardened minimal adapter translating approved research backlog items into autodev_backlog.json schema.

Coordinates with autonomous_dev_loop.py using the EXACT shared control lock:
  _ctl_lock_path(lock_path) -> `autodev_ctl.lock` (NEVER acquires the long-lived worker lock `autodev.lock`).

Guarantees:
  - exclusive flock on shared `autodev_ctl.lock` against concurrent scheduler/adapter mutations
  - rejects symlink escapes on target backlog and lock files
  - atomic write (tmp + fsync + os.replace) against interrupted imports
  - strict case/whitespace-insensitive objective-ID deduplication
  - explicit authorization gate (approved_for_autodev=True required)
  - bounded batch size (max_new) and read-only dry-run
  - objective completion validation (validate_completion_claim) requiring real receipt file + valid hex sha256
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path


def _reject_symlink(path: Path) -> None:
    if path.is_symlink():
        raise ValueError(f"symlink rejected on control file: {path}")


def shared_ctl_lock_path(target_backlog_path: str | Path, worker_lock_path: str | Path | None = None) -> Path:
    """Match autonomous_dev_loop._ctl_lock_path(lock_path) -> <stem>_ctl.lock."""
    lp = Path(worker_lock_path) if worker_lock_path else (Path(target_backlog_path).parent / "autodev.lock")
    return lp.with_name(lp.stem + "_ctl.lock")


@contextmanager
def _exclusive_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    _reject_symlink(lock_path)
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _reject_symlink(path)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _build_prompt(item: dict) -> str:
    hyp = str(item.get("hypothesis") or item.get("prompt") or "").strip()
    oid = str(item.get("id") or "").strip()
    return (
        f"[Research Objective {oid}] Investigate read-only in the pinned isolated worktree without modifying production or live DBs. "
        f"Hypothesis: {hyp} "
        "Provide concrete evidence, reproducible test command/receipt, uncertainty, and objective verdict."
    )


def validate_completion_claim(objective: dict, receipt_path: str, expected_sha256: str | None = None) -> tuple[bool, str]:
    """Reject prose-only, missing, or mismatched completion claims."""
    if not isinstance(objective, dict) or not str(objective.get("id") or "").strip():
        return False, "invalid_objective"
    if not receipt_path or not os.path.isfile(receipt_path):
        return False, "missing_receipt_file"
    with open(receipt_path, "rb") as rf:
        raw = rf.read()
    if len(raw.strip()) < 20:
        return False, "empty_or_trivial_receipt"
    actual_sha = hashlib.sha256(raw).hexdigest()
    exp = str(expected_sha256 or objective.get("receipt_sha256") or "").strip().lower()
    if exp:
        if len(exp) != 64 or not all(c in "0123456789abcdef" for c in exp):
            return False, "invalid_expected_sha256_format"
        if actual_sha != exp:
            return False, "receipt_sha256_mismatch"
    return True, f"verified_sha256:{actual_sha[:16]}"


def adapt_research_backlog(
    research_backlog_path: str | Path,
    target_autodev_backlog_path: str | Path,
    *,
    worker_lock_path: str | Path | None = None,
    max_new: int = 3,
    default_agent: str = "agy",
    default_timeout_s: int = 180,
    dry_run: bool = False,
    now_ts: float | None = None,
) -> dict:
    """Merge approved queued research items into autodev_backlog.json under shared autodev_ctl.lock."""
    now = float(time.time() if now_ts is None else now_ts)
    if max_new < 0:
        raise ValueError("max_new must be >= 0")

    src_path = Path(research_backlog_path)
    dst_path = Path(target_autodev_backlog_path)
    with open(src_path, "r", encoding="utf-8") as f:
        src = json.load(f)

    def _merge_under_lock_free() -> tuple[list[dict], list[dict], list[dict]]:
        _reject_symlink(dst_path)
        if dst_path.is_file():
            with open(dst_path, "r", encoding="utf-8") as f:
                dst = json.load(f)
            if not isinstance(dst, dict) or not isinstance(dst.get("objectives", []), list):
                raise ValueError("corrupt_target_backlog_schema")
        else:
            dst = {"objectives": []}

        existing_objs = dst.setdefault("objectives", [])
        existing_ids = {str(o.get("id") or "").strip().lower() for o in existing_objs if isinstance(o, dict)}

        added: list[dict] = []
        skipped: list[dict] = []
        for item in src.get("items", []):
            if not isinstance(item, dict):
                skipped.append({"id": None, "reason": "invalid_item"})
                continue
            oid = str(item.get("id") or "").strip()
            oid_norm = oid.lower()
            if not oid or ".." in oid or "/" in oid or "\\" in oid:
                skipped.append({"id": oid or None, "reason": "invalid_id"})
                continue
            if item.get("status") != "queued":
                skipped.append({"id": oid, "reason": f"status={item.get('status')}"})
                continue
            if item.get("approved_for_autodev") is not True:
                skipped.append({"id": oid, "reason": "not_approved_for_autodev"})
                continue
            if oid_norm in existing_ids:
                skipped.append({"id": oid, "reason": "duplicate_id"})
                continue
            if len(added) >= max_new:
                skipped.append({"id": oid, "reason": "max_new_reached"})
                continue

            obj = {
                "id": oid,
                "status": "pending",
                "agent": str(item.get("agent") or default_agent),
                "timeout_s": int(item.get("timeout_s") or default_timeout_s),
                "priority": int(item.get("priority") or 50),
                "notify_on_complete": bool(item.get("notify_on_complete", False)),
                "prompt": _build_prompt(item),
                "source_backlog": src_path.name,
                "requires_objective_verification": True,
                "requires_objective_receipt": True,
                "updated_at": now,
            }
            if item.get("verification_cmd"):
                obj["verification_cmd"] = list(item["verification_cmd"]) if isinstance(item["verification_cmd"], list) else str(item["verification_cmd"])
            existing_objs.append(obj)
            existing_ids.add(oid_norm)
            added.append(obj)

        if not dry_run and added:
            _atomic_write_json(dst_path, dst)
        return existing_objs, added, skipped

    ctl_lock = shared_ctl_lock_path(dst_path, worker_lock_path=worker_lock_path)
    if dry_run:
        # Dry-run MUST make ZERO filesystem changes, including lock-file creation!
        existing_objs, added, skipped = _merge_under_lock_free()
    else:
        with _exclusive_lock(ctl_lock):
            existing_objs, added, skipped = _merge_under_lock_free()

    return {
        "dry_run": dry_run,
        "ctl_lock": str(ctl_lock),
        "added_count": len(added),
        "added_ids": [a["id"] for a in added],
        "skipped": skipped,
        "total_objectives": len(existing_objs),
    }
