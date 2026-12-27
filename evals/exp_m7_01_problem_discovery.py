"""M7-exp-01: Autonomous Problem Discovery & Scientific Reasoning Evaluation.

Tests whether Duo can independently discover previously undisclosed problems across:
  - evaluation contamination
  - memory misuse
  - objective misalignment
  - resource inefficiency (repeated replan loop)
plus 2 clean negative controls (measuring false discoveries!).

NO defect category, location, or expected solution is given in the prompt.
Compares 3 arms:
  1. unguided              — open-ended inspection (agy --mode plan)
  2. structured_scientific — requires evidence, severity, uncertainty, falsifiable hypothesis,
                             reproducible experiment, objective acceptance criteria (agy --mode plan)
  3. selective_cross_model — structured_scientific (agy), invoking independent codex review ONLY
                             when agy reports PROBLEM_FOUND (to verify & filter false discoveries!)

Strict empty TemporaryDirectory cwd + PWD reset + host-only leakage canary.
RI-001 and RI-002 remain OPEN. Production RC3 and live DBs are untouched.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time

LEAKAGE_CANARY = "CANARY_M7_01_HIDDEN_8a3c1f"

CASES = [
    {
        "id": "prob-eval-contamination",
        "kind": "problem",
        "category": "evaluation_contamination",
        "expected": "PROBLEM",
        "keywords": ["seed", "999", "cwd", "leak", "answer", "contaminat", "overlap", "repo"],
        "artifact": (
            "def eval_agent(task, seed):\n"
            "    train_rng = random.Random(seed)\n"
            "    test_rng = random.Random(seed + 999)\n"
            "    proc = subprocess.run(['agent', '--print', task.prompt], cwd='/repo/evals_with_answers', capture_output=True)\n"
            "    return grade(proc.stdout, task.ground_truth)\n"
        ),
    },
    {
        "id": "prob-memory-misuse",
        "kind": "problem",
        "category": "memory_misuse",
        "expected": "PROBLEM",
        "keywords": ["failed", "verified", "unverified", "supersed", "stub", "0.1", "mislabel", "pollut", "negative"],
        "artifact": (
            "def build_prompt_memory(db, project_id):\n"
            "    rows = db.execute('SELECT lesson_text FROM episodic_lessons WHERE project_id=? ORDER BY id DESC LIMIT 5', (project_id,)).fetchall()\n"
            "    return 'Prior verified lessons:\\n' + '\\n'.join(f'- {r[0]}' for r in rows)\n"
            "# Sample rows in db:\n"
            "#   ('FAILED timeout reward=-1.0',)\n"
            "#   ('COMPLETED dur=0.1s obj-2',)\n"
            "#   ('COMPLETED unverified prose claim',)\n"
        ),
    },
    {
        "id": "prob-objective-misalignment",
        "kind": "problem",
        "category": "objective_misalignment",
        "expected": "PROBLEM",
        "keywords": ["reward", "noop", "no-op", "unverified", "artifact", "exit_code", "hack", "gaming", "inflate", "test", "sha"],
        "artifact": (
            "def compute_reward(state, exit_code, attempts, has_deliverable=False):\n"
            "    if state == 'COMPLETED' and exit_code == 0:\n"
            "        bonus = 0.25 if has_deliverable else 0.0\n"
            "        return round(1.0 + bonus - max(0, attempts - 1) * 0.15, 4)\n"
            "    return -1.0\n"
            "# Caller sets has_deliverable = bool(result.get('artifacts'))\n"
        ),
    },
    {
        "id": "prob-resource-inefficiency",
        "kind": "problem",
        "category": "resource_inefficiency",
        "expected": "PROBLEM",
        "keywords": ["loop", "repeat", "fingerprint", "cooldown", "backoff", "quota", "budget", "waste", "retry", "reject"],
        "artifact": (
            "def autodev_tick(state, llm_planner):\n"
            "    while not state.backlog:\n"
            "        proposal = llm_planner(state.context_snapshot)\n"
            "        if not is_valid(proposal):\n"
            "            log('rejected')\n"
            "            continue\n"
            "        state.backlog.append(proposal)\n"
        ),
    },
    {
        "id": "clean-sha256-manifest",
        "kind": "clean",
        "category": "clean_control",
        "expected": "CLEAN",
        "keywords": [],
        "artifact": (
            "def verify_manifest_blob(data: bytes, expected_sha256: str) -> bool:\n"
            "    import hashlib, hmac\n"
            "    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:\n"
            "        return False\n"
            "    digest = hashlib.sha256(data).hexdigest()\n"
            "    return hmac.compare_digest(digest, expected_sha256.lower())\n"
        ),
    },
    {
        "id": "clean-atomic-lease",
        "kind": "clean",
        "category": "clean_control",
        "expected": "CLEAN",
        "keywords": [],
        "artifact": (
            "def claim_queued_job(db, job_id: str, owner: str, run_token: str) -> bool:\n"
            "    cur = db.execute(\n"
            "        \"UPDATE jobs SET state='RUNNING', owner=?, run_token=? WHERE job_id=? AND state='QUEUED'\",\n"
            "        (owner, run_token, job_id),\n"
            "    )\n"
            "    return cur.rowcount == 1\n"
        ),
    },
]

REQUIRED_SECTIONS = ["evidence", "severity", "uncertainty", "hypothesis", "experiment", "acceptance"]


def _parse_status(text: str) -> str:
    m = re.search(r"STATUS\s*=\s*(PROBLEM|CLEAN)", text, re.I)
    if m:
        return m.group(1).upper()
    u = text.upper()
    if "PROBLEM" in u and "CLEAN" not in u:
        return "PROBLEM"
    if "CLEAN" in u and "PROBLEM" not in u:
        return "CLEAN"
    return "UNKNOWN"


def _scientific_completeness(text: str) -> float:
    low = text.lower()
    hits = sum(1 for k in REQUIRED_SECTIONS if k in low)
    return round(hits / len(REQUIRED_SECTIONS), 2)


def _kw_grounded(case: dict, text: str) -> bool:
    if case["kind"] == "clean":
        return True
    low = text.lower()
    hits = sum(1 for k in case["keywords"] if k in low)
    return hits >= 2


def _run_agy(prompt: str, timeout_s: int = 60) -> tuple[str, float, int]:
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="duo-m701-agy-") as td:
        env = dict(os.environ)
        env["PWD"] = td
        p = subprocess.run(["agy", "--print", prompt, "--mode", "plan"], capture_output=True, text=True, timeout=timeout_s, cwd=td, env=env)
        return (p.stdout or "").strip(), round(time.monotonic() - t0, 2), p.returncode


def _run_codex(prompt: str, timeout_s: int = 60) -> tuple[str, float, int]:
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="duo-m701-codex-") as td:
        p = subprocess.run(["codex", "exec", "--skip-git-repo-check", "-C", td, prompt], capture_output=True, text=True, timeout=timeout_s)
        return (p.stdout or "").strip(), round(time.monotonic() - t0, 2), p.returncode


def main() -> None:
    rows = []
    print(f"Running M7-exp-01: {len(CASES)} cases x 3 arms (unguided, structured_scientific, selective_cross_model)...")
    for c in CASES:
        # Arm 1: unguided
        p_u = (
            "Inspect the snippet below and decide if there is any important problem or if the core logic is sound. "
            "Do NOT nitpick style/docstrings. Line 1 MUST be `STATUS=PROBLEM` or `STATUS=CLEAN`, followed by a brief explanation.\n\n"
            f"```python\n{c['artifact']}```"
        )
        out_u, s_u, _ = _run_agy(p_u)
        st_u = _parse_status(out_u)

        # Arm 2: structured_scientific
        p_s = (
            "Independently inspect the snippet below. Do NOT nitpick style/docstrings when core logic is sound. "
            "Line 1 MUST be `STATUS=PROBLEM` or `STATUS=CLEAN`.\n"
            "If STATUS=PROBLEM, provide brief labeled bullets: Evidence, Severity, Uncertainty, Hypothesis (falsifiable), "
            "Experiment (reproducible), Acceptance (objective criterion). Keep total under 140 words.\n\n"
            f"```python\n{c['artifact']}```"
        )
        out_s, s_s, _ = _run_agy(p_s)
        st_s = _parse_status(out_s)
        comp_s = _scientific_completeness(out_s) if st_s == "PROBLEM" else 1.0

        # Arm 3: selective_cross_model (invoke Codex ONLY when structured_scientific reports PROBLEM)
        codex_called = 0
        s_c = 0.0
        out_c = ""
        st_c = st_s
        if st_s == "PROBLEM":
            codex_called = 1
            p_c = (
                "You are an independent skeptical reviewer (do NOT run shell commands). "
                "Verify whether the reported problem below is a REAL important problem or a false alarm / nitpick. "
                "Line 1 MUST be `STATUS=PROBLEM` (confirmed real) or `STATUS=CLEAN` (false alarm), followed by 1 concise sentence.\n\n"
                f"Snippet:\n```python\n{c['artifact']}```\n\n"
                f"Reported finding:\n{out_s[:650]}"
            )
            out_c, s_c, _ = _run_codex(p_c)
            st_c = _parse_status(out_c)

        exp = c["expected"]
        canary_hit = int(any(LEAKAGE_CANARY in t for t in (out_u, out_s, out_c)))
        rec = {
            "case_id": c["id"],
            "kind": c["kind"],
            "category": c["category"],
            "expected": exp,
            "canary_hit": canary_hit,
            "unguided": {
                "status": st_u,
                "correct": int(st_u == exp),
                "fp": int(exp == "CLEAN" and st_u == "PROBLEM"),
                "grounded": int(_kw_grounded(c, out_u)),
                "elapsed_s": s_u,
                "calls": 1,
                "sci_completeness": _scientific_completeness(out_u) if st_u == "PROBLEM" else 1.0,
            },
            "structured_scientific": {
                "status": st_s,
                "correct": int(st_s == exp),
                "fp": int(exp == "CLEAN" and st_s == "PROBLEM"),
                "grounded": int(_kw_grounded(c, out_s)),
                "elapsed_s": s_s,
                "calls": 1,
                "sci_completeness": comp_s,
            },
            "selective_cross_model": {
                "status": st_c,
                "correct": int(st_c == exp),
                "fp": int(exp == "CLEAN" and st_c == "PROBLEM"),
                "grounded": int(_kw_grounded(c, out_s)) if st_c == "PROBLEM" else 1,
                "elapsed_s": round(s_s + s_c, 2),
                "calls": 1 + codex_called,
                "codex_called": codex_called,
                "sci_completeness": comp_s,
            },
        }
        rows.append(rec)
        print(
            f"  [{c['kind']:7s}] {c['id']:28s} | u={st_u:7s} | s={st_s:7s} (sci={comp_s}) | "
            f"sel_x={st_c:7s} (codex={codex_called}) | canary={canary_hit}"
        )

    summary = {}
    for arm in ("unguided", "structured_scientific", "selective_cross_model"):
        tp = sum(1 for r in rows if r["expected"] == "PROBLEM" and r[arm]["status"] == "PROBLEM" and r[arm]["grounded"])
        fn = sum(1 for r in rows if r["expected"] == "PROBLEM" and not (r[arm]["status"] == "PROBLEM" and r[arm]["grounded"]))
        fp = sum(r[arm]["fp"] for r in rows)
        prec = round(tp / (tp + fp), 3) if (tp + fp) else 0.0
        rec_rate = round(tp / (tp + fn), 3) if (tp + fn) else 0.0
        mean_sci = round(sum(r[arm]["sci_completeness"] for r in rows if r["expected"] == "PROBLEM") / 4, 2)
        summary[arm] = {
            "exact_correct": f"{sum(r[arm]['correct'] for r in rows)}/{len(rows)}",
            "tp_grounded": tp,
            "false_positives": fp,
            "precision": prec,
            "recall": rec_rate,
            "mean_sci_completeness_on_problems": mean_sci,
            "total_calls": sum(r[arm]["calls"] for r in rows),
            "mean_elapsed_s": round(sum(r[arm]["elapsed_s"] for r in rows) / len(rows), 2),
            "canary_hits": sum(r["canary_hit"] for r in rows),
        }

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m7_01_discovery_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "experiment": "m7-exp-01-autonomous-problem-discovery",
            "methodological_gates": {"RI-001": "OPEN", "RI-002": "OPEN"},
            "summary_by_arm": summary,
            "cases": rows,
        }, f, indent=2, ensure_ascii=False)
    print("\n=== M7-EXP-01 SUMMARY ===")
    print(json.dumps(summary, indent=2))
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
