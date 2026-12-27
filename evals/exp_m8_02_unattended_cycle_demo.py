"""M8-exp-02: Unattended Bounded Research Cycle Demo (Strictly Isolated Temp Sandbox).

Demonstrates end-to-end without manual prompting or touching live DBs/services:
  1. Adapt approved research items via engine/research_backlog_adapter.py
  2. Pick highest-priority pending objective
  3. Execute isolated deterministic verification experiment (e.g. non-hex SHA-256 input edge case
     flagged as ambiguous during M7!)
  4. Record objective SHA-256-verified receipt & update candidate knowledge store
  5. Mark objective completed and automatically select the next queued objective
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import tempfile
import time

ENGINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import research_backlog_adapter as rba  # noqa: E402


def _verify_manifest_blob_under_test(data: bytes, expected_sha256: str) -> bool:
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
        return False
    digest = hashlib.sha256(data).hexdigest()
    return hmac.compare_digest(digest, expected_sha256.lower())


def run_demo() -> dict:
    trace = []
    with tempfile.TemporaryDirectory(prefix="duo-m8-cycle-") as td:
        src_backlog = os.path.join(td, "research_backlog.json")
        dst_backlog = os.path.join(td, "autodev_backlog.json")
        knowledge_path = os.path.join(td, "candidate_knowledge.json")
        receipt_path = os.path.join(td, "receipt_obj1.json")

        with open(src_backlog, "w", encoding="utf-8") as f:
            json.dump({
                "items": [
                    {
                        "id": "demo-m7-sha256-nonascii-edge",
                        "status": "queued",
                        "priority": 1,
                        "approved_for_autodev": True,
                        "hypothesis": "Non-ASCII 64-char expected_sha256 crashes hmac.compare_digest with TypeError instead of returning False.",
                    },
                    {
                        "id": "demo-next-objective",
                        "status": "queued",
                        "priority": 2,
                        "approved_for_autodev": True,
                        "hypothesis": "Placeholder follow-up objective verified as selectable after objective 1 completes.",
                    },
                ]
            }, f, indent=2)

        # 1. Adapt approved items into isolated autodev_backlog.json schema
        adapt_res = rba.adapt_research_backlog(src_backlog, dst_backlog, max_new=2, dry_run=False)
        trace.append({"step": "adapt_backlog", "result": adapt_res})

        # 2. Pick highest-priority pending objective
        bl = json.load(open(dst_backlog, encoding="utf-8"))
        pending = sorted([o for o in bl["objectives"] if o["status"] == "pending"], key=lambda x: x["priority"])
        selected = pending[0]
        trace.append({"step": "select_objective", "objective_id": selected["id"]})

        # 3. Execute deterministic experiment testing the M7 clean-sha256-manifest ambiguity!
        non_ascii_64 = "é" * 64
        crashed = False
        err_type = None
        returned = None
        try:
            returned = _verify_manifest_blob_under_test(b"hello", non_ascii_64)
        except Exception as exc:
            crashed = True
            err_type = type(exc).__name__

        verdict = "CONFIRMED_REAL_DEFECT" if crashed else "REFUTED_SAFE"
        receipt = {
            "objective_id": selected["id"],
            "timestamp": int(time.time()),
            "test_input": "non_ascii_64_char_str",
            "crashed": crashed,
            "error_type": err_type,
            "returned": returned,
            "verdict": verdict,
        }
        raw_receipt = json.dumps(receipt, sort_keys=True).encode("utf-8")
        receipt["receipt_sha256"] = hashlib.sha256(raw_receipt).hexdigest()
        with open(receipt_path, "wb") as f:
            f.write(json.dumps(receipt, indent=2).encode("utf-8"))
        trace.append({"step": "execute_and_verify", "receipt": receipt})

        # 4. Update candidate knowledge store (still NOT promoted to production!)
        lesson = {
            "source_objective_id": selected["id"],
            "evidence": f"deterministic probe receipt sha256:{receipt['receipt_sha256'][:16]} ({err_type})",
            "applicability": "Python str inputs passed to hmac.compare_digest(hex_digest, untrusted_str)",
            "counterexample": "ASCII hex strings or bytes inputs do not trigger TypeError",
            "uncertainty": "Depends on Python hmac.compare_digest ASCII-only str contract",
            "invalidation_condition": "validate hex charset or encode to bytes before compare_digest",
            "promotion_status": "candidate_only_not_promoted",
        }
        with open(knowledge_path, "w", encoding="utf-8") as f:
            json.dump({"lessons": [lesson]}, f, indent=2)
        trace.append({"step": "update_candidate_knowledge", "lesson": lesson})

        # 5. Mark objective completed & select next queued objective automatically
        selected["status"] = "completed"
        selected["receipt_sha256"] = receipt["receipt_sha256"]
        with open(dst_backlog, "w", encoding="utf-8") as f:
            json.dump(bl, f, indent=2)
        next_pending = sorted([o for o in bl["objectives"] if o["status"] == "pending"], key=lambda x: x["priority"])
        next_obj = next_pending[0]["id"] if next_pending else None
        trace.append({"step": "select_next_objective", "next_objective_id": next_obj})

    return {
        "experiment": "m8-exp-02-unattended-cycle-demo",
        "sandbox_isolated": True,
        "live_db_touched": False,
        "m7_sha256_ambiguity_resolved": verdict,
        "next_objective_selected": next_obj,
        "trace": trace,
    }


if __name__ == "__main__":
    res = run_demo()
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m8_02_unattended_cycle_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in res.items() if k != "trace"}, indent=2))
    print(f"Saved: {out_path}")
