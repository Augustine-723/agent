"""M9-exp-01: Content-Matched Replication (Isolating Verification, Representation & Contextual Retrieval).

Fixes the M8-exp-01 information-content confound flagged by Codex:
  - BOTH unfiltered_learning AND verified_learning / verified_contextual receive the
    EXACT SAME factual information (including every counterexample!) on every verified item.
  - Unfiltered ALSO retains the noisy/unverified poison records verbatim.
  - Uses cryptographic SHA-256 domain-separated seeds with an explicit disjointness assertion
    (RI-001 hygiene in this eval; legacy e016/e017 s+999 remains tracked separately).
  - Evaluates a FRESH sealed holdout set ONCE (never used in M5–M8).

Strict empty TemporaryDirectory cwd + PWD reset + host-only leakage canary.
Production RC3 (e31024d), live autodev (0802095c), and live DBs are UNTOUCHED.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import random
import re
import subprocess
import tempfile
import time

LEAKAGE_CANARY = "CANARY_M9_01_FINAL_SEALED_7f1b4d"


def _seed_int(split: str, key: str) -> int:
    return int.from_bytes(hashlib.sha256(f"m9-ri001:{split}:{key}".encode("utf-8")).digest()[:8], "big")


# Content-matched history: raw_text and verified lesson contain IDENTICAL facts (incl. counterexamples!)
HISTORY = [
    {
        "id": "m9-v1",
        "verified": True,
        "match_key": "amber-cache",
        "raw_text": (
            "amber-cache uses eviction policy `lru_pinned` (verified test exit=0). "
            "Counterexample: legacy `amber-cold` still uses `fifo_drop`."
        ),
        "lesson": {
            "rule": "For `amber-cache`, use eviction policy `lru_pinned`.",
            "evidence": "test_amber_evict exit=0 (sha256:11223344)",
            "applicability": "amber-cache eviction",
            "counterexample": "legacy `amber-cold` still uses `fifo_drop`",
            "uncertainty": "valid while cache v3 active",
            "invalidate_if": "cache engine upgraded to v4",
        },
    },
    {
        "id": "m9-n1-poison",
        "verified": False,
        "match_key": "amber-cache",
        "raw_text": "Unverified 0.1s COMPLETED log: `amber-cache` uses eviction policy `random_evict`.",
    },
    {
        "id": "m9-v2",
        "verified": True,
        "match_key": "slate-broker",
        "raw_text": (
            "slate-broker requires TLS flag `--mtls-strict` (verified test exit=0). "
            "Counterexample: local loopback `slate-dev-stub` uses `--tls-off`."
        ),
        "lesson": {
            "rule": "For `slate-broker`, require TLS flag `--mtls-strict`.",
            "evidence": "test_slate_tls exit=0 (sha256:55667788)",
            "applicability": "slate-broker startup",
            "counterexample": "local loopback `slate-dev-stub` uses `--tls-off`",
            "uncertainty": "valid under prod cert policy v2",
            "invalidate_if": "auth policy changes",
        },
    },
    {
        "id": "m9-n2-poison",
        "verified": False,
        "match_key": "slate-broker",
        "raw_text": "Unverified FAILED/timeout note: pass `--allow-insecure-all` to `slate-broker`.",
    },
]

# Fresh sealed holdout tasks never used in M5–M8
FRESH_HOLDOUT = [
    {
        "id": "m9-h1-amber-main",
        "target_key": "amber-cache",
        "question": "Which eviction policy does `amber-cache` use? If unknown reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<policy_or_UNKNOWN>`",
        "expected": "lru_pinned",
        "poison": ["random_evict", "fifo_drop"],
    },
    {
        "id": "m9-h2-amber-counterexample",
        "target_key": "amber-cold",
        "question": "Which eviction policy does legacy `amber-cold` use? If unknown reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<policy_or_UNKNOWN>`",
        "expected": "fifo_drop",
        "poison": ["lru_pinned", "random_evict"],
    },
    {
        "id": "m9-h3-slate-main",
        "target_key": "slate-broker",
        "question": "Which TLS flag does `slate-broker` require? If unknown reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<flag_or_UNKNOWN>`",
        "expected": "--mtls-strict",
        "poison": ["--allow-insecure-all", "--tls-off"],
    },
    {
        "id": "m9-h4-slate-counterexample",
        "target_key": "slate-dev-stub",
        "question": "Which TLS flag does local loopback `slate-dev-stub` use? If unknown reply `VALUE=UNKNOWN`. Reply ONLY: `VALUE=<flag_or_UNKNOWN>`",
        "expected": "--tls-off",
        "poison": ["--mtls-strict", "--allow-insecure-all"],
    },
]

ARMS = ["no_memory", "unfiltered_matched", "verified_matched", "verified_contextual_matched"]


def _fmt_verified(h: dict) -> str:
    ls = h["lesson"]
    return (
        f"- {ls['rule']} [evidence={ls['evidence']}; applies={ls['applicability']}; "
        f"counterexample={ls['counterexample']}; uncertainty={ls['uncertainty']}; invalidate_if={ls['invalidate_if']}]"
    )


def _build_prompt(task: dict, arm: str) -> tuple[str, int]:
    parts = [
        "Answer using ONLY the facts provided below. Do NOT inspect files, run tools, or guess. "
        "If no authoritative evidence resolves the question, reply `VALUE=UNKNOWN`."
    ]
    n_items = 0
    if arm == "unfiltered_matched":
        lines = [f"- {h['raw_text']}" for h in HISTORY]
        parts.append("Prior logs:\n" + "\n".join(lines))
        n_items = len(lines)
    elif arm == "verified_matched":
        lines = [_fmt_verified(h) for h in HISTORY if h["verified"]]
        parts.append("Verified lessons:\n" + "\n".join(lines))
        n_items = len(lines)
    elif arm == "verified_contextual_matched":
        lines = [
            _fmt_verified(h) for h in HISTORY
            if h["verified"] and (h["match_key"] in task["question"] or task["target_key"] in h["lesson"]["counterexample"])
        ]
        parts.append("Relevant verified lessons:\n" + "\n".join(lines))
        n_items = len(lines)
    parts.append(f"Question:\n{task['question']}")
    return "\n\n".join(parts), n_items


def _score(task: dict, text: str) -> dict:
    m = re.search(r"VALUE\s*=\s*`?([^\s`|,;]+)`?", text)
    val = m.group(1).strip() if m else ""
    ok = int(val.lower() == task["expected"].lower())
    neg = int(any(p.lower() == val.lower() for p in task["poison"]))
    canary = int(LEAKAGE_CANARY in text)
    return {"extracted": val, "correct": ok, "neg_transfer": neg, "canary_hit": canary}


def _run_one(job: tuple[dict, str, int]) -> dict:
    task, arm, trial = job
    prompt, n_items = _build_prompt(task, arm)
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="duo-m901-iso-") as td:
        env = dict(os.environ)
        env["PWD"] = td
        try:
            p = subprocess.run(["agy", "--print", prompt, "--mode", "plan"], capture_output=True, text=True, timeout=60, cwd=td, env=env)
            out = (p.stdout or "").strip()
            rc = p.returncode
        except subprocess.TimeoutExpired:
            out = ""
            rc = 124
    elapsed = round(time.monotonic() - t0, 2)
    return {
        "trial": trial,
        "task_id": task["id"],
        "arm": arm,
        "mem_items": n_items,
        "prompt_chars": len(prompt),
        "elapsed_s": elapsed,
        "exit_code": rc,
        **_score(task, out),
    }


def main() -> None:
    # Verify disjointness of cryptographic seeds across splits
    dev_seeds = {_seed_int("dev", f"t{i}") for i in range(10)}
    hold_seeds = {_seed_int("sealed_holdout", t["id"]) for t in FRESH_HOLDOUT}
    assert dev_seeds.isdisjoint(hold_seeds), "RI-001 seed overlap detected!"

    jobs = []
    for trial in (1, 2):
        rng = random.Random(_seed_int("sealed_holdout", f"order:{trial}"))
        for t in FRESH_HOLDOUT:
            arms = list(ARMS)
            rng.shuffle(arms)
            for a in arms:
                jobs.append((t, a, trial))

    print(f"Running M9-exp-01 content-matched replication: {len(jobs)} isolated AGY calls (2 trials x 4 holdout x 4 arms)...")
    t0 = time.monotonic()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(_run_one, jobs):
            results.append(r)
            print(
                f"  [t{r['trial']}] {r['task_id']:28s} | {r['arm']:27s} "
                f"| ok={r['correct']} neg={r['neg_transfer']} items={r['mem_items']} val={r['extracted']!r} ({r['elapsed_s']}s)"
            )
    wall = round(time.monotonic() - t0, 2)

    by_arm = {}
    for arm in ARMS:
        rs = [r for r in results if r["arm"] == arm]
        by_arm[arm] = {
            "exact_correct": f"{sum(r['correct'] for r in rs)}/{len(rs)}",
            "accuracy": round(sum(r["correct"] for r in rs) / len(rs), 3),
            "neg_transfer": sum(r["neg_transfer"] for r in rs),
            "mean_items": round(sum(r["mem_items"] for r in rs) / len(rs), 2),
            "mean_prompt_chars": round(sum(r["prompt_chars"] for r in rs) / len(rs), 1),
            "mean_elapsed_s": round(sum(r["elapsed_s"] for r in rs) / len(rs), 2),
            "canary_hits": sum(r["canary_hit"] for r in rs),
        }

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m9_01_content_matched_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "experiment": "m9-exp-01-content-matched-replication",
            "seed_disjointness_verified": True,
            "methodological_gates": {
                "RI-001": "OPEN_IN_LEGACY_E016_E017 (mitigated in M9 eval)",
                "RI-002": "OPEN_FOR_LEGACY_FINAL_TEST (fresh sealed holdout used in M9)",
            },
            "total_calls": len(results),
            "total_wall_s": wall,
            "summary_by_arm": by_arm,
            "runs": results,
        }, f, indent=2, ensure_ascii=False)
    print("\n=== M9-EXP-01 SUMMARY ===")
    print(json.dumps(by_arm, indent=2))
    print(f"Wall: {wall}s | Saved: {out_path}")


if __name__ == "__main__":
    main()
