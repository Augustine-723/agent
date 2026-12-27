"""Hardened minimal adapter translating approved research backlog items into autodev_backlog.json schema.

Preserves single-scheduler architecture (zero second scheduler).
Guarantees:
  - exclusive file lock (fcntl.flock) against concurrent imports/writes
  - atomic write (tmp + fsync + os.replace) against interrupted imports
  - strict objective-ID deduplication (case/whitespace normalized)
  - explicit authorization gate (approved_for_autodev=True required)
  - bounded batch size (max_new)
  - objective completion validation (validate_completion_claim) requiring real receipt file + sha256
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from contextlib import contextmanager


@contextmanager
def _exclusive_lock(lock_path: str):
    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _atomic_write_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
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
        f"[Research Objective {oid}] Investigate in an isolated worktree without modifying production or live DBs. "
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
    research_backlog_path: str,
    target_autodev_backlog_path: str,
    *,
    max_new: int = 3,
    default_agent: str = "agy",
    default_timeout_s: int = 180,
    dry_run: bool = False,
    now_ts: float | None = None,
) -> dict:
    """Merge approved queued research items into autodev_backlog.json format safely under lock."""
    now = float(time.time() if now_ts is None else now_ts)
    if max_new < 0:
        raise ValueError("max_new must be >= 0")

    with open(research_backlog_path, "r", encoding="utf-8") as f:
        src = json.load(f)

    # Coordinate with autonomous_dev_loop.py using the exact same autodev.lock mutex.
    lock_path = os.path.join(os.path.dirname(os.path.abspath(target_autodev_backlog_path)), "autodev.lock")
    with _exclusive_lock(lock_path):
        if os.path.isfile(target_autodev_backlog_path):
            with open(target_autodev_backlog_path, "r", encoding="utf-8") as f:
                dst = json.load(f)
        else:
            dst = {"objectives": []}

        existing_objs = dst.setdefault("objectives", [])
        existing_ids = {str(o.get("id") or "").strip().lower() for o in existing_objs}

        added: list[dict] = []
        skipped: list[dict] = []
        for item in src.get("items", []):
            if not isinstance(item, dict):
                skipped.append({"id": None, "reason": "invalid_item"})
                continue
            oid = str(item.get("id") or "").strip()
            oid_norm = oid.lower()
            if not oid:
                skipped.append({"id": None, "reason": "missing_id"})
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
                "source_backlog": os.path.basename(research_backlog_path),
                "requires_objective_receipt": True,
                "updated_at": now,
            }
            existing_objs.append(obj)
            existing_ids.add(oid_norm)
            added.append(obj)

        if not dry_run and added:
            _atomic_write_json(target_autodev_backlog_path, dst)

    return {
        "dry_run": dry_run,
        "added_count": len(added),
        "added_ids": [a["id"] for a in added],
        "skipped": skipped,
        "total_objectives": len(existing_objs),
    }
