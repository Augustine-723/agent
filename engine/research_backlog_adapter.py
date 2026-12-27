"""Minimal isolated adapter to import approved research backlog items into autodev_backlog.json schema.

Does NOT introduce a second scheduler. Does NOT modify any live file by default.
Preserves:
  - objective identity & strict deduplication (never re-enqueues existing or completed IDs)
  - authorization gate (requires explicit approved_for_autodev=True)
  - bounded batch size (max_new)
  - read-only dry-run option
"""
from __future__ import annotations

import json
import os
import time


def _build_prompt(item: dict) -> str:
    hyp = str(item.get("hypothesis") or item.get("prompt") or "").strip()
    oid = str(item.get("id") or "").strip()
    return (
        f"[Research Objective {oid}] Investigate in an isolated worktree without modifying production or live DBs. "
        f"Hypothesis: {hyp} "
        "Provide concrete evidence, reproducible test command/receipt, uncertainty, and objective verdict."
    )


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
    """Merge approved queued research items into autodev_backlog.json format idempotently."""
    now = float(time.time() if now_ts is None else now_ts)
    with open(research_backlog_path, "r", encoding="utf-8") as f:
        src = json.load(f)

    if os.path.isfile(target_autodev_backlog_path):
        with open(target_autodev_backlog_path, "r", encoding="utf-8") as f:
            dst = json.load(f)
    else:
        dst = {"objectives": []}

    existing_objs = dst.setdefault("objectives", [])
    existing_ids = {str(o.get("id") or "").strip() for o in existing_objs}

    added: list[dict] = []
    skipped: list[dict] = []
    for item in src.get("items", []):
        oid = str(item.get("id") or "").strip()
        if not oid:
            skipped.append({"id": None, "reason": "missing_id"})
            continue
        if item.get("status") != "queued":
            skipped.append({"id": oid, "reason": f"status={item.get('status')}"})
            continue
        if item.get("approved_for_autodev") is not True:
            skipped.append({"id": oid, "reason": "not_approved_for_autodev"})
            continue
        if oid in existing_ids:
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
        existing_ids.add(oid)
        added.append(obj)

    if not dry_run and added:
        os.makedirs(os.path.dirname(os.path.abspath(target_autodev_backlog_path)), exist_ok=True)
        tmp = f"{target_autodev_backlog_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dst, f, indent=2, ensure_ascii=False)
        os.replace(tmp, target_autodev_backlog_path)

    return {
        "dry_run": dry_run,
        "added_count": len(added),
        "added_ids": [a["id"] for a in added],
        "skipped": skipped,
        "total_objectives": len(existing_objs),
    }
