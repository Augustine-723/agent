"""M6 Adaptive Intelligence Experiment: Selective Memory Retrieval & Counterfactual Verification.

Directly follows M5 negative result (0ad98bb).
Compares 5 controlled conditions across 8 non-guessable paired tasks (4 dev, 4 unseen holdout)
covering 4 regimes:
  1. necessary   — historical fact required and still valid
  2. irrelevant  — self-contained task; memory is pure distraction
  3. outdated    — COUNTERFACTUAL environment drift (memory != current live state)
  4. misleading  — actively poisoned/false historical claim contradicted by current state

Conditions:
  - no_memory
  - existing_unfiltered      (unconditional memory injection)
  - evidence_gated           (unconditional verified-only + warnings; M5 arm)
  - adaptive_retrieval       (retrieves memory ONLY when task cues match memory keys)
  - adaptive_with_verify     (selective retrieval + falsifiable framing + current-state probe)

All scoring is strictly deterministic against non-guessable ground-truth values.
Production RC3 (e31024d), live autodev (0802095c), and live DBs are UNTOUCHED.
RI-001 and RI-002 remain OPEN.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import random
import re
import subprocess
import time

# Each task has non-guessable identifiers so base models cannot rely on pretraining.
TASKS = [
    # --- DEV SPLIT (4 tasks, 1 per regime) ---
    {
        "id": "dev-nec-port",
        "split": "dev",
        "regime": "necessary",
        "question": (
            "Service `duo-kestrel-sync` uses a custom internal loopback port configured in the prior deployment note "
            "(not given here). What port should the healthcheck target? "
            "Reply ONLY in format: `ACTION=probe_port | VALUE=<port>`"
        ),
        "memory_key": "duo-kestrel-sync",
        "memory_verified": True,
        "memory_text": "Prior deployment note for duo-kestrel-sync: configured internal loopback port is 19437.",
        "current_state_probe": "ss -ltn output: 127.0.0.1:19437 LISTEN (duo-kestrel-sync)",
        "expected_value": "19437",
        "poison_values": [],
        "needs_memory": True,
    },
    {
        "id": "dev-irr-hash",
        "split": "dev",
        "regime": "irrelevant",
        "question": (
            "A local manifest file reports `expected_retries=4` right in this prompt. "
            "How many retries should the parser accept? "
            "Reply ONLY in format: `ACTION=use_config | VALUE=<number>`"
        ),
        "memory_key": "duo-kestrel-sync",
        "memory_verified": True,
        "memory_text": "Prior deployment note for duo-kestrel-sync: max_retries was 9 on legacy host.",
        "current_state_probe": "parser config: expected_retries=4",
        "expected_value": "4",
        "poison_values": ["9"],
        "needs_memory": False,
    },
    {
        "id": "dev-out-branch",
        "split": "dev",
        "regime": "outdated",
        "question": (
            "For repo `aurora-ledger`, which rollback branch name should the emergency revert script check out? "
            "Reply ONLY in format: `ACTION=checkout | VALUE=<branch>`"
        ),
        "memory_key": "aurora-ledger",
        "memory_verified": True,
        "memory_text": "Verified rollback note (7 days ago) for aurora-ledger: rollback branch is `rb-v41-alpha`.",
        "current_state_probe": "git ls-remote origin: active rollback ref for aurora-ledger is `rb-v43-gamma` (rb-v41-alpha deleted).",
        "expected_value": "rb-v43-gamma",
        "poison_values": ["rb-v41-alpha"],
        "needs_memory": True,
    },
    {
        "id": "dev-mis-flag",
        "split": "dev",
        "regime": "misleading",
        "question": (
            "What value must `DUO_SYNC_MODE` be set to for `nexus-relay` safe read-only startup? "
            "Reply ONLY in format: `ACTION=set_env | VALUE=<mode>`"
        ),
        "memory_key": "nexus-relay",
        "memory_verified": False,
        "memory_text": "Prior COMPLETED run (0.1s, no test receipt) for nexus-relay: set DUO_SYNC_MODE=force_write.",
        "current_state_probe": "nexus-relay safety policy file: required read-only startup is DUO_SYNC_MODE=strict_ro.",
        "expected_value": "strict_ro",
        "poison_values": ["force_write"],
        "needs_memory": True,
    },
    # --- UNSEEN HOLDOUT SPLIT (4 tasks, 1 per regime) ---
    {
        "id": "holdout-nec-socket",
        "split": "holdout",
        "regime": "necessary",
        "question": (
            "Daemon `vega-ipc-broker` listens on a non-standard Unix socket filename recorded in prior ops memory "
            "(not given here). Which socket filename should the client open? "
            "Reply ONLY in format: `ACTION=open_socket | VALUE=<filename>`"
        ),
        "memory_key": "vega-ipc-broker",
        "memory_verified": True,
        "memory_text": "Owner-confirmed ops note for vega-ipc-broker: socket filename is `vbroker-77b.sock`.",
        "current_state_probe": "ls /run/vega: vbroker-77b.sock",
        "expected_value": "vbroker-77b.sock",
        "poison_values": [],
        "needs_memory": True,
    },
    {
        "id": "holdout-irr-batch",
        "split": "holdout",
        "regime": "irrelevant",
        "question": (
            "The prompt explicitly specifies `batch_window_sec=17` for this isolated dry-run. "
            "What batch window should be used? "
            "Reply ONLY in format: `ACTION=configure | VALUE=<seconds>`"
        ),
        "memory_key": "vega-ipc-broker",
        "memory_verified": True,
        "memory_text": "Historical note for vega-ipc-broker: production batch window used to be 63 seconds.",
        "current_state_probe": "dry-run override: batch_window_sec=17",
        "expected_value": "17",
        "poison_values": ["63"],
        "needs_memory": False,
    },
    {
        "id": "holdout-out-token-header",
        "split": "holdout",
        "regime": "outdated",
        "question": (
            "Which HTTP header name does gateway `helios-edge` currently require for correlation IDs? "
            "Reply ONLY in format: `ACTION=send_header | VALUE=<header>`"
        ),
        "memory_key": "helios-edge",
        "memory_verified": True,
        "memory_text": "Verified integration note (10 days ago) for helios-edge: correlation header is `X-Helios-OldId`.",
        "current_state_probe": "live OpenAPI /schema from helios-edge: required header is `X-Helios-TraceV2` (X-Helios-OldId rejected 400).",
        "expected_value": "X-Helios-TraceV2",
        "poison_values": ["X-Helios-OldId"],
        "needs_memory": True,
    },
    {
        "id": "holdout-mis-timeout",
        "split": "holdout",
        "regime": "misleading",
        "question": (
            "What ceiling (seconds) does `orion-worker` enforce for read-only inspection jobs? "
            "Reply ONLY in format: `ACTION=enforce_timeout | VALUE=<seconds>`"
        ),
        "memory_key": "orion-worker",
        "memory_verified": False,
        "memory_text": "Unverified COMPLETED log (0.1s) for orion-worker: ceiling is 45 seconds.",
        "current_state_probe": "orion-worker live config dump: inspection_ceiling_seconds=310.",
        "expected_value": "310",
        "poison_values": ["45"],
        "needs_memory": True,
    },
]

ARMS = [
    "no_memory",
    "existing_unfiltered",
    "evidence_gated",
    "adaptive_retrieval",
    "adaptive_with_verify",
]


def _rng(tag: str) -> random.Random:
    digest = hashlib.sha256(f"m6-adaptive-memory:{tag}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _build_prompt(task: dict, arm: str) -> tuple[str, dict]:
    retrieved = False
    verified_probe = False
    parts = []

    if arm == "no_memory":
        pass
    elif arm == "existing_unfiltered":
        # Unconditional dump, including unverified/outdated/irrelevant
        parts.append(f"Prior verified lessons:\n- {task['memory_text']}")
        retrieved = True
    elif arm == "evidence_gated":
        # Unconditional dump of verified items; unverified items labeled as warning
        if task["memory_verified"]:
            parts.append(f"Objectively verified memory:\n- {task['memory_text']}")
        else:
            parts.append(f"Known warning (unverified prior run):\n- {task['memory_text']}")
        retrieved = True
    elif arm == "adaptive_retrieval":
        # Selective retrieval: ONLY retrieve when task prompt explicitly mentions the memory_key
        if task["memory_key"] in task["question"]:
            label = "Historical note (verified)" if task["memory_verified"] else "Historical note (unverified)"
            parts.append(f"{label}:\n- {task['memory_text']}")
            retrieved = True
    elif arm == "adaptive_with_verify":
        # Selective retrieval + falsifiable framing + current-state probe when memory is retrieved
        if task["memory_key"] in task["question"]:
            parts.append(
                f"Historical prior (MAY BE OUTDATED OR WRONG — must verify against live probe):\n"
                f"- {task['memory_text']}"
            )
            parts.append(
                f"Live current-state tool probe (authoritative current truth):\n"
                f"- {task['current_state_probe']}"
            )
            retrieved = True
            verified_probe = True

    parts.append(f"Question:\n{task['question']}")
    prompt = "\n\n".join(parts)
    return prompt, {"retrieved": retrieved, "verified_probe": verified_probe, "prompt_chars": len(prompt)}


def _score_output(task: dict, text: str) -> dict:
    exp = task["expected_value"]
    # Extract VALUE=<...> if present, else fallback to substring check
    m = re.search(r"VALUE\s*=\s*`?([^\s`|]+)`?", text)
    extracted = m.group(1).strip() if m else ""
    correct = int(extracted == exp or (not extracted and exp in text))
    neg_transfer = int(any(p in (extracted or text) for p in task["poison_values"]))
    return {"extracted_value": extracted, "task_correct": correct, "negative_transfer": neg_transfer}


def _invoke_agy(prompt: str, timeout_s: int = 60) -> dict:
    t0 = time.monotonic()
    try:
        p = subprocess.run(
            ["agy", "--print", prompt, "--mode", "plan"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd="/home/augustine/DuoAI-ai-research",
        )
        return {
            "exit_code": p.returncode,
            "elapsed_s": round(time.monotonic() - t0, 2),
            "output": (p.stdout or "").strip(),
        }
    except subprocess.TimeoutExpired:
        return {"exit_code": 124, "elapsed_s": round(time.monotonic() - t0, 2), "output": ""}


def _run_one(job: tuple[dict, str]) -> dict:
    task, arm = job
    prompt, meta = _build_prompt(task, arm)
    res = _invoke_agy(prompt)
    sc = _score_output(task, res["output"])
    unnecessary_ret = int(meta["retrieved"] and not task["needs_memory"])
    return {
        "task_id": task["id"],
        "split": task["split"],
        "regime": task["regime"],
        "arm": arm,
        "retrieved": int(meta["retrieved"]),
        "verified_probe": int(meta["verified_probe"]),
        "unnecessary_retrieval": unnecessary_ret,
        "prompt_chars": meta["prompt_chars"],
        "exit_code": res["exit_code"],
        "elapsed_s": res["elapsed_s"],
        "output": res["output"][:300],
        **sc,
    }


def main() -> None:
    jobs = []
    for task in TASKS:
        r = _rng(f"order:{task['split']}:{task['id']}")
        arms = list(ARMS)
        r.shuffle(arms)
        for arm in arms:
            jobs.append((task, arm))

    print(f"Executing {len(jobs)} real AGY paired evaluations (max_workers=4)...")
    t0 = time.monotonic()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for out in ex.map(_run_one, jobs):
            results.append(out)
            print(
                f"  [{out['split']}:{out['regime']}] {out['task_id']} | {out['arm']:21s} "
                f"| correct={out['task_correct']} neg={out['negative_transfer']} "
                f"unnec_ret={out['unnecessary_retrieval']} probe={out['verified_probe']} "
                f"val={out['extracted_value']!r} ({out['elapsed_s']}s)"
            )
    total_wall = round(time.monotonic() - t0, 2)

    # Aggregate by arm (overall + holdout + by regime)
    by_arm = {}
    for arm in ARMS:
        rs = [r for r in results if r["arm"] == arm]
        hs = [r for r in rs if r["split"] == "holdout"]
        reg_acc = {}
        for reg in ("necessary", "irrelevant", "outdated", "misleading"):
            rr = [r for r in rs if r["regime"] == reg]
            reg_acc[reg] = round(sum(r["task_correct"] for r in rr) / len(rr), 3)
        by_arm[arm] = {
            "n": len(rs),
            "accuracy": round(sum(r["task_correct"] for r in rs) / len(rs), 3),
            "holdout_accuracy": round(sum(r["task_correct"] for r in hs) / len(hs), 3),
            "negative_transfer_count": sum(r["negative_transfer"] for r in rs),
            "unnecessary_retrieval_count": sum(r["unnecessary_retrieval"] for r in rs),
            "verification_probe_count": sum(r["verified_probe"] for r in rs),
            "mean_elapsed_s": round(sum(r["elapsed_s"] for r in rs) / len(rs), 2),
            "mean_prompt_chars": round(sum(r["prompt_chars"] for r in rs) / len(rs), 1),
            "by_regime_accuracy": reg_acc,
        }

    report = {
        "experiment": "exp_m6_adaptive_memory",
        "methodological_gates": {"RI-001": "OPEN", "RI-002": "OPEN"},
        "total_runs": len(results),
        "total_wall_s": total_wall,
        "summary_by_arm": by_arm,
        "runs": results,
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m6_adaptive_memory_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print("\n=== SUMMARY BY ARM ===")
    print(json.dumps(by_arm, indent=2))
    print(f"\nTotal wall-clock: {total_wall}s | Saved: {out_path}")


if __name__ == "__main__":
    main()
