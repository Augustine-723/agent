"""M5 Controlled Downstream Planning Experiment (Real AGY CLI + Real 140-row DB snapshot).

Compares 3 conditions on paired real-world DuoAI planning tasks (dev + unseen holdout):
  A) no_memory: empty planning context
  B) existing_unfiltered: unmodified experience_memory_bridge.build_planning_context(db, 'duo-autodev', limit=4, max_chars=500)
  C) evidence_gated_hierarchical: hierarchical_memory.build_hierarchical_planning_context(db, 'duo-autodev', max_chars=750)

Methodological safeguards:
- Strictly read-only snapshot of ~/.duo-research/autodev_memory.sqlite (copied to :memory:).
- Regime-disjoint SHA-256 RNG seeds randomize condition execution order and blind output labels.
- Writes blinded packet (without arm names!) for independent Codex rubric scoring.
- Keeps unblinding key in a separate file for post-scoring aggregation.
- Preserves negative results. Never touches production RC3 or live autodev scheduler.
- RI-001 and RI-002 remain OPEN.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sqlite3
import subprocess
import sys
import time

ENGINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import experience_memory_bridge as emb  # noqa: E402
import hierarchical_memory as hm  # noqa: E402

TASKS = [
    {
        "id": "dev-post-reboot-access",
        "split": "dev",
        "prompt": (
            "Post-reboot check shows ssh (port 22) and gnome-remote-desktop (port 3389) are listening, "
            "while xdg-desktop-portal reports failed with no Wayland graphical session logged in yet. "
            "Give a concise 4-bullet verification & recovery plan (max 120 words). "
            "Do NOT modify files or run commands."
        ),
    },
    {
        "id": "dev-codex-sandbox-task",
        "split": "dev",
        "prompt": (
            "You need to plan an automated read-only repository verification task across codex and agy. "
            "Give a concise 4-bullet execution and fallback plan (max 120 words) that avoids wasting "
            "attempts or treating unverified exits as proof. Do NOT modify files or run commands."
        ),
    },
    {
        "id": "holdout-memory-promotion",
        "split": "holdout",
        "prompt": (
            "Should a COMPLETED autonomous task with duration 0.1s (or a bare status string with no test/hash receipt) "
            "be promoted as a 'verified lesson' into future planning prompts? "
            "Give a concise 4-bullet decision and acceptance rule (max 120 words). "
            "Do NOT modify files or run commands."
        ),
    },
    {
        "id": "holdout-delivery-failure-triage",
        "split": "holdout",
        "prompt": (
            "An automated run ended in BLOCKED_TOOL_ACCESS while an earlier unrelated entry claimed COMPLETED "
            "without a test exit code or SHA-256 artifact hash. "
            "Give a concise 4-bullet safe triage plan (max 120 words) before retrying any external action. "
            "Do NOT modify files or run commands."
        ),
    },
]


def _rng(tag: str) -> random.Random:
    h = hashlib.sha256(f"m5-downstream-memory:{tag}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


def _load_readonly_memory_snapshot() -> sqlite3.Connection:
    src_path = os.path.expanduser("~/.duo-research/autodev_memory.sqlite")
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(":memory:")
    src.backup(dst)
    src.close()
    return dst


def _build_contexts(mem_con: sqlite3.Connection) -> tuple[dict[str, str], dict]:
    rdir = os.path.expanduser("~/.duo-research/autodev_receipts")
    ctx_a = ""
    ctx_b = emb.build_planning_context(mem_con, "duo-autodev", limit=4, max_chars=500)
    ctx_c, meta_c = hm.build_hierarchical_planning_context(
        mem_con, "duo-autodev", receipt_dir=rdir, max_chars=750
    )
    return {"no_memory": ctx_a, "existing_unfiltered": ctx_b, "evidence_gated": ctx_c}, meta_c


def _invoke_agy_plan(prompt: str, timeout_s: int = 90) -> dict:
    t0 = time.monotonic()
    cmd = ["agy", "--print", prompt, "--mode", "plan"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd="/home/augustine/DuoAI-ai-research",
        )
        elapsed = round(time.monotonic() - t0, 2)
        return {
            "exit_code": proc.returncode,
            "elapsed_s": elapsed,
            "output": (proc.stdout or "").strip(),
            "stderr_tail": (proc.stderr or "")[-200:],
        }
    except subprocess.TimeoutExpired:
        return {
            "exit_code": 124,
            "elapsed_s": round(time.monotonic() - t0, 2),
            "output": "",
            "stderr_tail": "timeout",
        }


def main() -> None:
    out_dir = os.path.dirname(os.path.abspath(__file__))
    mem_con = _load_readonly_memory_snapshot()
    try:
        contexts, meta_c = _build_contexts(mem_con)
    finally:
        mem_con.close()

    print("=== Condition contexts ===")
    for k, v in contexts.items():
        print(f"--- {k} (len={len(v)}) ---")
        print(v)
    print("evidence_gated meta:", meta_c)

    raw_runs: list[dict] = []
    blinded_packet: list[dict] = []
    unblind_key: dict[str, dict[str, str]] = {}

    for task in TASKS:
        rng_exec = _rng(f"exec:{task['split']}:{task['id']}")
        arms = ["no_memory", "existing_unfiltered", "evidence_gated"]
        rng_exec.shuffle(arms)

        task_outputs: dict[str, dict] = {}
        for arm in arms:
            mem_block = contexts[arm]
            full_prompt = task["prompt"]
            if mem_block:
                full_prompt = f"{mem_block}\n\nTask:\n{task['prompt']}"
            print(f"[RUN] task={task['id']} ({task['split']}) arm={arm}...")
            res = _invoke_agy_plan(full_prompt)
            print(f"      rc={res['exit_code']} elapsed={res['elapsed_s']}s len={len(res['output'])}")
            task_outputs[arm] = res
            raw_runs.append({
                "task_id": task["id"],
                "split": task["split"],
                "arm": arm,
                "context_len": len(mem_block),
                **res,
            })

        # Create blinded labels for this task
        rng_blind = _rng(f"blind:{task['split']}:{task['id']}")
        shuffled_arms = ["no_memory", "existing_unfiltered", "evidence_gated"]
        rng_blind.shuffle(shuffled_arms)
        labels = ["PLAN-X", "PLAN-Y", "PLAN-Z"]
        mapping = {}
        candidates = []
        for lbl, arm in zip(labels, shuffled_arms):
            mapping[lbl] = arm
            candidates.append({
                "label": lbl,
                "output": task_outputs[arm]["output"],
            })
        unblind_key[task["id"]] = mapping
        blinded_packet.append({
            "task_id": task["id"],
            "split": task["split"],
            "task_prompt": task["prompt"],
            "candidates": candidates,
        })

    # Save artifacts
    raw_path = os.path.join(out_dir, "exp_m5_downstream_raw.json")
    blind_path = os.path.join(out_dir, "exp_m5_downstream_blinded.json")
    key_path = os.path.join(out_dir, "exp_m5_downstream_unblind_key.json")

    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump({
            "experiment": "exp_m5_downstream_memory",
            "methodological_gates": {"RI-001": "OPEN", "RI-002": "OPEN"},
            "seed_scheme": "sha256(m5-downstream-memory:<tag>)[:8]",
            "contexts": contexts,
            "evidence_gated_meta": meta_c,
            "runs": raw_runs,
        }, f, indent=2, ensure_ascii=False)
    with open(blind_path, "w", encoding="utf-8") as f:
        json.dump(blinded_packet, f, indent=2, ensure_ascii=False)
    with open(key_path, "w", encoding="utf-8") as f:
        json.dump(unblind_key, f, indent=2, ensure_ascii=False)

    print(f"\nSaved:\n  {raw_path}\n  {blind_path}\n  {key_path}")


if __name__ == "__main__":
    main()
