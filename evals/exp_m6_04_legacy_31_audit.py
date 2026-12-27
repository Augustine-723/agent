"""M6-exp-04: Read-Only Independent Re-Verification of the 31 Legacy Episodic Lessons with Disk Receipts.

Never modifies ~/.duo-research/autodev_memory.sqlite or any receipt file.
Classifies each receipt strictly by objective evidence present inside the receipt markdown:
  - reproducible_test_receipt: cites explicit unittest/pytest execution counts AND OK/passed
  - blocked_or_sandbox_failure: explicitly states sandbox blocked / could not read / denied
  - prose_only_unverified: narrative summary without reproducible test exit/count receipt
  - missing_or_empty: unreadable or empty file
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3

DB_PATH = os.path.expanduser("~/.duo-research/autodev_memory.sqlite")
REC_DIR = os.path.expanduser("~/.duo-research/autodev_receipts")

_TEST_OK_RE = re.compile(r"(?:Ran\s+\d+\s+tests?\s+in\s+[0-9.]+s.*?\bOK\b|\d+\s+passed|unittest.*?\bOK\b)", re.S | re.I)
_BLOCKED_RE = re.compile(r"(?:couldn['’]t read|sandbox blocked|permission denied|access request was rejected|BLOCKED_TOOL_ACCESS)", re.I)
_COMMIT_RE = re.compile(r"\b[0-9a-f]{7,40}\b")


def main() -> None:
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT id, source_task_id, agent_id, outcome_state, reward, lesson_text, provenance_json "
        "FROM episodic_lessons ORDER BY id ASC"
    ).fetchall()
    con.close()

    audited = []
    counts: dict[str, int] = {}
    for rid, tid, agent, state, rew, text, pj in rows:
        try:
            prov = json.loads(pj) if pj else {}
        except Exception:
            prov = {}
        obj_id = str(prov.get("objective_id") or "").strip()
        if state != "COMPLETED" or not obj_id or "/" in obj_id or ".." in obj_id:
            continue
        rpath = os.path.join(REC_DIR, f"{obj_id}.md")
        if not os.path.isfile(rpath):
            continue
        raw = open(rpath, "rb").read()
        sha = hashlib.sha256(raw).hexdigest()
        body = raw.decode("utf-8", errors="replace")
        has_test_ok = bool(_TEST_OK_RE.search(body))
        has_blocked = bool(_BLOCKED_RE.search(body))
        has_sha = bool(_COMMIT_RE.search(body))
        if len(body.strip()) < 20:
            verdict = "missing_or_empty"
        elif has_blocked and not has_test_ok:
            verdict = "masked_blocked_marked_completed"
        elif has_test_ok:
            verdict = "reproducible_test_receipt"
        else:
            verdict = "prose_only_unverified"
        counts[verdict] = counts.get(verdict, 0) + 1
        audited.append({
            "db_id": rid,
            "objective_id": obj_id,
            "agent": agent,
            "db_outcome_state": state,
            "db_reward": rew,
            "receipt_bytes": len(raw),
            "receipt_sha256": sha[:16],
            "has_test_ok": has_test_ok,
            "has_blocked_marker": has_blocked,
            "mentions_commit_sha": has_sha,
            "verdict": verdict,
        })

    out = {
        "experiment": "m6-exp-04-legacy-31-receipt-reverification",
        "read_only": True,
        "total_legacy_db_rows": len(rows),
        "matched_completed_with_receipt": len(audited),
        "verdict_counts": counts,
        "items": audited,
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m6_04_legacy_31_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in out.items() if k != "items"}, indent=2))
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
