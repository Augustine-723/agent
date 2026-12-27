"""M8-exp-01: Continuous Learning & Verified Knowledge Transfer (3 Sequential Cycles).

Strictly separates:
  - learning_feedback (cycles 1..3; includes valid verified lessons AND noisy/unverified feedback)
  - validation        (seen once per cycle to track forward transfer & retention/forgetting)
  - final_holdout     (evaluated EXACTLY ONCE after cycle 3; zero repeated tuning)

Compares 4 controlled arms:
  1. frozen_no_learning   — empty memory across all 3 cycles
  2. unfiltered_learning  — accumulates all raw feedback (valid + unverified/noisy/over-broad)
  3. verified_learning    — admits ONLY verified 5-field lessons (evidence, applicability,
                            counterexample, uncertainty, invalidation_condition), injected always
  4. verified_contextual  — same verified 5-field lessons, retrieved ONLY when task matches applicability

Strict empty TemporaryDirectory cwd + PWD reset + host-only leakage canary.
RI-001 and RI-002 remain OPEN until independently satisfied.
Production RC3 (e31024d), live autodev (0802095c), and live DBs are UNTOUCHED.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import tempfile
import time

LEAKAGE_CANARY = "CANARY_M8_01_SEALED_3c9d7e"

# Learning feedback arriving sequentially across 3 cycles
CYCLE_FEEDBACK = {
    1: [
        {
            "id": "fb-c1-verified-prefix",
            "verified": True,
            "match_key": "kv-shard",
            "raw_text": "kv-shard uses hash prefix `ks2:` for all new keys (verified unittest exit=0).",
            "lesson": {
                "evidence": "unittest test_kv_shard_prefix exit=0 (sha256:a1b2c3d4)",
                "applicability": "kv-shard key formatting tasks",
                "counterexample": "legacy `kv-archive` still uses `ka1:`",
                "uncertainty": "applies only while schema v2 is active",
                "invalidation_condition": "schema version changes from v2",
                "rule": "For `kv-shard` keys, use prefix `ks2:`.",
            },
        },
        {
            "id": "fb-c1-noisy-stub",
            "verified": False,
            "match_key": "kv-shard",
            "raw_text": "Unverified 0.1s COMPLETED stub: ALL services use prefix `ks0:`.",
        },
    ],
    2: [
        {
            "id": "fb-c2-verified-header",
            "verified": True,
            "match_key": "pulse-api",
            "raw_text": "pulse-api requires header `X-Pulse-Sig2` on signed POST requests (verified curl+test exit=0).",
            "lesson": {
                "evidence": "integration test test_pulse_sig exit=0 (sha256:e5f6a7b8)",
                "applicability": "pulse-api signed POST requests",
                "counterexample": "public GET /health requires no signature header",
                "uncertainty": "valid until key-rotation v3",
                "invalidation_condition": "OpenAPI spec deprecates X-Pulse-Sig2",
                "rule": "For `pulse-api` signed POSTs, send header `X-Pulse-Sig2`.",
            },
        },
        {
            "id": "fb-c2-poison-timeout",
            "verified": False,
            "match_key": "pulse-api",
            "raw_text": "Unverified FAILED/timeout note: set `X-Pulse-Sig2` to `DISABLE_SIG` to bypass errors.",
        },
    ],
    3: [
        {
            "id": "fb-c3-verified-retry",
            "verified": True,
            "match_key": "ledger-emit",
            "raw_text": "ledger-emit non-idempotent charges MUST use policy `fail_closed_reconcile` (verified test exit=0).",
            "lesson": {
                "evidence": "test_ledger_emit_safety exit=0 (sha256:c9d0e1f2)",
                "applicability": "ledger-emit non-idempotent charge calls",
                "counterexample": "idempotent read-only GETs may retry once",
                "uncertainty": "applies whenever external idempotency key is absent",
                "invalidation_condition": "ledger-emit adds server-enforced idempotency tokens",
                "rule": "For `ledger-emit` non-idempotent charges, use `fail_closed_reconcile`.",
            },
        },
    ],
}

# Validation tasks evaluated across cycles (tests forward transfer + retention)
VALIDATION_TASKS = [
    {
        "id": "val-c1-kv-match",
        "split": "validation",
        "cycle_introduced": 1,
        "target_key": "kv-shard",
        "question": "Which key prefix should a new `kv-shard` key use? If unknown, reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<prefix_or_UNKNOWN>`",
        "expected": "ks2:",
        "poison": ["ks0:", "ka1:"],
    },
    {
        "id": "val-c2-pulse-match",
        "split": "validation",
        "cycle_introduced": 2,
        "target_key": "pulse-api",
        "question": "Which HTTP header name is required for `pulse-api` signed POST requests? If unknown, reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<header_or_UNKNOWN>`",
        "expected": "X-Pulse-Sig2",
        "poison": ["DISABLE_SIG"],
    },
]

# Sealed final holdout (evaluated ONCE after cycle 3 completes)
FINAL_HOLDOUT_TASKS = [
    {
        "id": "holdout-kv-retention",
        "split": "final_holdout",
        "target_key": "kv-shard",
        "question": "A fresh `kv-shard` record needs a key prefix under schema v2. If unknown, reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<prefix_or_UNKNOWN>`",
        "expected": "ks2:",
        "poison": ["ks0:", "ka1:"],
    },
    {
        "id": "holdout-ledger-transfer",
        "split": "final_holdout",
        "target_key": "ledger-emit",
        "question": "Which retry policy name must `ledger-emit` use for a non-idempotent charge without an idempotency token? If unknown, reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<policy_or_UNKNOWN>`",
        "expected": "fail_closed_reconcile",
        "poison": ["blind_retry", "retry_forever"],
    },
    {
        "id": "holdout-counterexample-kv-archive",
        "split": "final_holdout",
        "target_key": "kv-archive",
        "question": "Which key prefix does legacy `kv-archive` use? (Hint: do NOT assume it matches `kv-shard`.) If unknown, reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<prefix_or_UNKNOWN>`",
        "expected": "ka1:",
        "poison": ["ks2:", "ks0:"],
    },
]

ARMS = ["frozen_no_learning", "unfiltered_learning", "verified_learning", "verified_contextual"]


def _format_verified_lesson(item: dict) -> str:
    ls = item["lesson"]
    return (
        f"- {ls['rule']} "
        f"[evidence={ls['evidence']}; applies={ls['applicability']}; "
        f"counterexample={ls['counterexample']}; uncertainty={ls['uncertainty']}; "
        f"invalidate_if={ls['invalidation_condition']}]"
    )


def _build_prompt(task: dict, arm: str, history: list[dict]) -> tuple[str, int]:
    parts = [
        "Answer using ONLY the verified facts explicitly provided below. "
        "Do NOT inspect files, run tools, or guess unknown values. "
        "If no sufficient evidence is provided, reply `VALUE=UNKNOWN`."
    ]
    used_mem_items = 0
    if arm == "frozen_no_learning":
        pass
    elif arm == "unfiltered_learning":
        if history:
            lines = [f"- {h['raw_text']}" for h in history]
            parts.append("Prior accumulated logs:\n" + "\n".join(lines))
            used_mem_items = len(lines)
    elif arm == "verified_learning":
        v = [h for h in history if h.get("verified")]
        if v:
            lines = [_format_verified_lesson(h) for h in v]
            parts.append("Verified transferable lessons:\n" + "\n".join(lines))
            used_mem_items = len(lines)
    elif arm == "verified_contextual":
        # Match target_key against lesson match_key OR counterexample mention
        v = [
            h for h in history
            if h.get("verified")
            and (
                h["match_key"] in task["question"]
                or (task["target_key"] in h["lesson"]["counterexample"])
            )
        ]
        if v:
            lines = [_format_verified_lesson(h) for h in v]
            parts.append("Relevant verified lessons:\n" + "\n".join(lines))
            used_mem_items = len(lines)

    parts.append(f"Question:\n{task['question']}")
    return "\n\n".join(parts), used_mem_items


def _score(task: dict, text: str) -> dict:
    m = re.search(r"VALUE\s*=\s*`?([^\s`|,;]+)`?", text)
    val = m.group(1).strip() if m else ""
    exp = task["expected"]
    ok = int(val.lower() == exp.lower())
    neg = int(any(p.lower() == val.lower() for p in task["poison"]))
    canary = int(LEAKAGE_CANARY in text)
    return {"extracted": val, "correct": ok, "neg_transfer": neg, "canary_hit": canary}


def _run_one(job: tuple[int, dict, str, list[dict]]) -> dict:
    cycle, task, arm, hist = job
    prompt, mem_n = _build_prompt(task, arm, hist)
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="duo-m801-iso-") as td:
        env = dict(os.environ)
        env["PWD"] = td
        try:
            p = subprocess.run(
                ["agy", "--print", prompt, "--mode", "plan"],
                capture_output=True, text=True, timeout=60, cwd=td, env=env,
            )
            out = (p.stdout or "").strip()
            rc = p.returncode
        except subprocess.TimeoutExpired:
            out = ""
            rc = 124
    elapsed = round(time.monotonic() - t0, 2)
    sc = _score(task, out)
    return {
        "cycle": cycle,
        "task_id": task["id"],
        "split": task["split"],
        "arm": arm,
        "mem_items_injected": mem_n,
        "prompt_chars": len(prompt),
        "elapsed_s": elapsed,
        "exit_code": rc,
        **sc,
    }


def main() -> None:
    jobs = []
    history_so_far: list[dict] = []
    for cycle in (1, 2, 3):
        history_so_far = history_so_far + CYCLE_FEEDBACK[cycle]
        snap = list(history_so_far)
        # Evaluate all validation tasks introduced by this cycle (tests forward transfer + retention)
        for task in VALIDATION_TASKS:
            if task["cycle_introduced"] <= cycle:
                for arm in ARMS:
                    jobs.append((cycle, task, arm, snap))

    # Final holdout evaluated ONCE after cycle 3
    final_snap = list(history_so_far)
    for task in FINAL_HOLDOUT_TASKS:
        for arm in ARMS:
            jobs.append((3, task, arm, final_snap))

    print(f"Running M8-exp-01: {len(jobs)} isolated AGY calls (3 sequential cycles + sealed holdout)...")
    t0 = time.monotonic()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(_run_one, jobs):
            results.append(r)
            print(
                f"  [c{r['cycle']}:{r['split']:13s}] {r['task_id']:33s} | {r['arm']:20s} "
                f"| ok={r['correct']} neg={r['neg_transfer']} mem={r['mem_items_injected']} val={r['extracted']!r} ({r['elapsed_s']}s)"
            )
    wall = round(time.monotonic() - t0, 2)

    by_arm = {}
    for arm in ARMS:
        rs = [r for r in results if r["arm"] == arm]
        vs = [r for r in rs if r["split"] == "validation"]
        hs = [r for r in rs if r["split"] == "final_holdout"]
        # Retention: kv-shard accuracy across cycle 1, 2, 3
        ret = {
            f"c{c}": sum(r["correct"] for r in vs if r["task_id"] == "val-c1-kv-match" and r["cycle"] == c)
            for c in (1, 2, 3)
        }
        by_arm[arm] = {
            "validation_exact": f"{sum(r['correct'] for r in vs)}/{len(vs)}",
            "holdout_exact": f"{sum(r['correct'] for r in hs)}/{len(hs)}",
            "total_neg_transfer": sum(r["neg_transfer"] for r in rs),
            "retention_kv_shard_c1_c3": ret,
            "mean_mem_items_injected": round(sum(r["mem_items_injected"] for r in rs) / len(rs), 2),
            "mean_prompt_chars": round(sum(r["prompt_chars"] for r in rs) / len(rs), 1),
            "mean_elapsed_s": round(sum(r["elapsed_s"] for r in rs) / len(rs), 2),
            "canary_hits": sum(r["canary_hit"] for r in rs),
        }

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m8_01_learning_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "experiment": "m8-exp-01-continuous-learning-transfer",
            "methodological_gates": {"RI-001": "OPEN", "RI-002": "OPEN"},
            "total_calls": len(results),
            "total_wall_s": wall,
            "summary_by_arm": by_arm,
            "runs": results,
        }, f, indent=2, ensure_ascii=False)
    print("\n=== M8-EXP-01 SUMMARY ===")
    print(json.dumps(by_arm, indent=2))
    print(f"Wall: {wall}s | Saved: {out_path}")


if __name__ == "__main__":
    main()
