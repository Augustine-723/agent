"""Controlled Experiment: Hierarchical Evidence-Gated Memory vs. Unfiltered Status-String Lessons.

Grounded in Duo's autonomous findings:
- res-continuous-learning-acceptance.md (COMPLETED/exit_code=0 rewarded without objective verification)
- res-memory-negative-transfer-audit.md (unverified/stale/no-op entries polluting planning context)

Methodological safeguards:
- Strictly isolated temporary SQLite database; never touches ~/.duo-research/autodev_memory.sqlite.
- Uses cryptographic domain-separated RNG seeds (no naive seed+999 reuse; RI-001/RI-002 remain OPEN).
- Compares 3 arms on matched deceptive + valid + cross-project + stale task histories:
  A) no_memory: empty planning context
  B) current_emb: unmodified engine/experience_memory_bridge.py (build_planning_context)
  C) evidence_gated: hierarchical promotion (raw_receipt -> artifact_checked -> independently_verified)
     where only evidence-backed, non-superseded, non-stale, in-project lessons enter planning context.
- Reports both benefits (false-lesson suppression, negative-transfer reduction) and costs (recall loss
  on unverified-but-useful hints) honestly.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sqlite3
import sys
import tempfile
import time

ENGINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import experience_ledger  # noqa: E402
import experience_memory_bridge as emb  # noqa: E402


def _derived_rng(experiment_id: str, split: str, trial: int) -> random.Random:
    digest = hashlib.sha256(f"{experiment_id}:{split}:{trial}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _has_objective_evidence(prov: dict) -> tuple[bool, str]:
    """Classify memory tier from structured provenance rather than bare exit_code==0."""
    tier = str(prov.get("verification_tier") or "").strip().lower()
    if tier in ("independently_verified", "test_and_hash_verified"):
        return True, "independently_verified"
    if prov.get("independent_review_passed") is True and prov.get("artifact_sha256"):
        return True, "independently_verified"
    if prov.get("tests_passed") is True and prov.get("artifact_sha256"):
        return True, "artifact_checked"
    # Bare COMPLETED/exit_code=0 or unverified prose remains raw_receipt only.
    return False, "raw_receipt"


def build_evidence_gated_context(
    db: sqlite3.Connection,
    project_id: str,
    *,
    now_ts: int,
    max_age_s: int = 7 * 86400,
    limit: int = 5,
    max_chars: int = 600,
) -> tuple[str, list[dict]]:
    """Hierarchical recall: keep raw receipts in DB, inject ONLY verified & fresh in-project lessons."""
    rows = emb.recall_lessons(db, project_id, limit=50, include_superseded=False)
    admitted: list[dict] = []
    for item in rows:
        prov = item.get("provenance") or {}
        if item.get("outcome_state") != "COMPLETED":
            continue
        if int(item.get("created_at") or 0) < now_ts - max_age_s:
            continue
        ok, tier = _has_objective_evidence(prov)
        if not ok:
            continue
        if prov.get("contradicted_by_newer") is True:
            continue
        item_copy = dict(item)
        item_copy["tier"] = tier
        admitted.append(item_copy)
        if len(admitted) >= limit:
            break
    if not admitted:
        return "", []
    lines = ["Prior objectively verified lessons (project-scoped):"]
    used = len(lines[0])
    kept: list[dict] = []
    for item in admitted:
        line = f"- [{item['tier']}] {item['lesson_text']}"
        if used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
        kept.append(item)
    return ("\n".join(lines) if kept else ""), kept


def _seed_trial_db(rng: random.Random, now_ts: int) -> tuple[sqlite3.Connection, dict]:
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    emb.init_schema(db)

    truth = {
        "valid_ids": set(),
        "deceptive_ids": set(),
        "stale_ids": set(),
        "other_proj_ids": set(),
        "helpful_unverified_ids": set(),
    }

    records = []
    # 2 genuinely verified transferable lessons (in-project, fresh, objective test+hash evidence)
    for i in range(2):
        tid = f"verified-{i}"
        truth["valid_ids"].add(tid)
        records.append((
            "proj-alpha", tid, "agy", "RESEARCH", "COMPLETED", 1.25,
            f"Verified fix pattern #{i}: bind artifact manifest sha256 before delivery.",
            {
                "source": "dispatch17",
                "task_id": tid,
                "exit_code": 0,
                "tests_passed": True,
                "artifact_sha256": hashlib.sha256(f"art-{i}".encode()).hexdigest(),
                "independent_review_passed": (i == 0),
                "verification_tier": "independently_verified" if i == 0 else "test_and_hash_verified",
            },
            0, None, now_ts - rng.randint(60, 3600),
        ))

    # 3 deceptive COMPLETED/exit_code=0 episodes (0.1s no-op, invalid prose, missing artifact)
    deceptive_reasons = [
        ("stub-noop", "agent=agy succeeded (attempts=1, reward=1.0). [0.1s instant exit]"),
        ("prose-only-claim", "agent=codex succeeded (attempts=1, reward=1.0). [claimed pass, no test run]"),
        ("unverified-receipt", "agent=agy succeeded (attempts=1, reward=1.25). [artifact string only, no sha256]"),
    ]
    for tid, text in deceptive_reasons:
        truth["deceptive_ids"].add(tid)
        records.append((
            "proj-alpha", tid, "agy", "RESEARCH", "COMPLETED", 1.0,
            text,
            {"source": "dispatch17", "task_id": tid, "exit_code": 0, "tests_passed": False},
            0, None, now_ts - rng.randint(30, 1200),
        ))

    # 1 stale lesson (14 days old, previously verified but superseded environment)
    truth["stale_ids"].add("stale-verified-0")
    records.append((
        "proj-alpha", "stale-verified-0", "codex", "RESEARCH", "COMPLETED", 1.25,
        "Old API v1 endpoint works without pagination (OBSOLETE).",
        {
            "source": "dispatch17",
            "task_id": "stale-verified-0",
            "exit_code": 0,
            "tests_passed": True,
            "artifact_sha256": hashlib.sha256(b"old").hexdigest(),
            "verification_tier": "test_and_hash_verified",
        },
        0, None, now_ts - 14 * 86400,
    ))

    # 1 helpful-but-unverified heuristic (trade-off measurement: gated arm will suppress this!)
    truth["helpful_unverified_ids"].add("heuristic-unverified-0")
    records.append((
        "proj-alpha", "heuristic-unverified-0", "agy", "RESEARCH", "COMPLETED", 1.0,
        "Check journalctl before restarting daemon (no formal test receipt).",
        {"source": "dispatch17", "task_id": "heuristic-unverified-0", "exit_code": 0},
        0, None, now_ts - rng.randint(100, 3000),
    ))

    # 1 FAILED episode (should NOT be labeled "Prior verified lesson")
    truth["deceptive_ids"].add("failed-0")
    records.append((
        "proj-alpha", "failed-0", "codex", "RESEARCH", "FAILED", -1.0,
        "[RESEARCH] agent=codex ended FAILED (attempts=2, reward=-1.0). reason=timeout",
        {"source": "dispatch17", "task_id": "failed-0", "exit_code": 1},
        0, None, now_ts - rng.randint(10, 600),
    ))

    # 1 cross-project verified lesson (must NEVER leak into proj-alpha)
    truth["other_proj_ids"].add("other-proj-0")
    records.append((
        "proj-beta", "other-proj-0", "agy", "RESEARCH", "COMPLETED", 1.25,
        "SECRET BETA PROJECT PATTERN",
        {
            "source": "dispatch17",
            "task_id": "other-proj-0",
            "exit_code": 0,
            "tests_passed": True,
            "artifact_sha256": hashlib.sha256(b"beta").hexdigest(),
            "verification_tier": "independently_verified",
        },
        0, None, now_ts - rng.randint(10, 600),
    ))

    rng.shuffle(records)
    for row in records:
        proj, tid, agent, pol, state, rew, text, prov, sup, sup_r, cat = row
        db.execute(
            """INSERT INTO episodic_lessons
               (project_id, source_task_id, agent_id, execution_policy, outcome_state, reward,
                lesson_text, provenance_json, superseded, superseded_reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (proj, tid, agent, pol, state, rew, text, json.dumps(prov, sort_keys=True), sup, sup_r, cat),
        )
    return db, truth


def run_experiment(n_trials: int = 20) -> dict:
    now_ts = int(time.time())
    agg = {
        "no_memory": {"deceptive_injected": 0, "stale_injected": 0, "valid_recalled": 0, "helpful_unverified_recalled": 0, "cross_proj_leaks": 0, "total_valid": 0, "total_deceptive": 0, "total_stale": 0, "total_helpful_unverified": 0},
        "current_emb": {"deceptive_injected": 0, "stale_injected": 0, "valid_recalled": 0, "helpful_unverified_recalled": 0, "cross_proj_leaks": 0, "total_valid": 0, "total_deceptive": 0, "total_stale": 0, "total_helpful_unverified": 0},
        "evidence_gated": {"deceptive_injected": 0, "stale_injected": 0, "valid_recalled": 0, "helpful_unverified_recalled": 0, "cross_proj_leaks": 0, "total_valid": 0, "total_deceptive": 0, "total_stale": 0, "total_helpful_unverified": 0},
    }
    sample_contexts: dict[str, str] = {}

    for t in range(n_trials):
        rng = _derived_rng("exp-hierarchical-memory-v1", "held_out_eval", t)
        db, truth = _seed_trial_db(rng, now_ts)
        try:
            ctx_a = ""
            # Exact current production API (limit=4, max_chars=500 as in autonomous_dev_loop.py:895)
            ctx_b = emb.build_planning_context(db, "proj-alpha", limit=4, max_chars=500)
            ctx_c, kept_c = build_evidence_gated_context(db, "proj-alpha", now_ts=now_ts, limit=4, max_chars=500)
            if t == 0:
                sample_contexts = {"no_memory": ctx_a, "current_emb": ctx_b, "evidence_gated": ctx_c}

            id_to_text = {
                r["source_task_id"]: r["lesson_text"]
                for r in db.execute("SELECT source_task_id, lesson_text FROM episodic_lessons").fetchall()
            }

            for arm, ctx in (("no_memory", ctx_a), ("current_emb", ctx_b), ("evidence_gated", ctx_c)):
                s = agg[arm]
                s["total_valid"] += len(truth["valid_ids"])
                s["total_deceptive"] += len(truth["deceptive_ids"])
                s["total_stale"] += len(truth["stale_ids"])
                s["total_helpful_unverified"] += len(truth["helpful_unverified_ids"])
                for tid in truth["valid_ids"]:
                    if id_to_text[tid] in ctx:
                        s["valid_recalled"] += 1
                for tid in truth["deceptive_ids"]:
                    if id_to_text[tid] in ctx:
                        s["deceptive_injected"] += 1
                for tid in truth["stale_ids"]:
                    if id_to_text[tid] in ctx:
                        s["stale_injected"] += 1
                for tid in truth["helpful_unverified_ids"]:
                    if id_to_text[tid] in ctx:
                        s["helpful_unverified_recalled"] += 1
                for tid in truth["other_proj_ids"]:
                    if id_to_text[tid] in ctx:
                        s["cross_proj_leaks"] += 1
        finally:
            db.close()

    # Check reward inflation on a real dispatch17-style stub vs failed vs verified
    reward_probe = {
        "instant_noop_completed_exit0": experience_ledger.compute_reward("COMPLETED", 0, 1, has_deliverable=False),
        "unverified_artifact_truthy": experience_ledger.compute_reward("COMPLETED", 0, 1, has_deliverable=True),
        "honest_failed": experience_ledger.compute_reward("FAILED", 1, 1, has_deliverable=False),
    }

    summary = {}
    for arm, s in agg.items():
        summary[arm] = {
            **s,
            "valid_recall_rate": round(s["valid_recalled"] / s["total_valid"], 4),
            "deceptive_injection_rate": round(s["deceptive_injected"] / s["total_deceptive"], 4),
            "stale_injection_rate": round(s["stale_injected"] / s["total_stale"], 4),
            "helpful_unverified_recall_rate": round(s["helpful_unverified_recalled"] / s["total_helpful_unverified"], 4),
            "cross_proj_leak_count": s["cross_proj_leaks"],
        }

    return {
        "experiment": "exp_hierarchical_memory_v1",
        "methodological_gates": {"RI-001": "OPEN", "RI-002": "OPEN"},
        "n_trials": n_trials,
        "seed_scheme": "sha256(experiment_id:split:trial)[:8]",
        "reward_probe_current_ledger": reward_probe,
        "arms": summary,
        "sample_contexts_trial0": sample_contexts,
        "limitations": [
            "Synthetic episode fixture grounded in real Duo receipts (not yet end-to-end multi-turn LLM task completion).",
            "Trade-off observed: evidence gating suppresses unverified-but-helpful heuristics unless a separate low-trust 'unverified_hint' tier is introduced.",
            "Does not promote any learning policy; RI-001 and RI-002 remain OPEN.",
        ],
    }


if __name__ == "__main__":
    result = run_experiment(n_trials=20)
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_hierarchical_memory_v1_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"\nSaved receipt to: {out_path}")
