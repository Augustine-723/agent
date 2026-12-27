"""M6-exp-03: Single-Agent vs. Cross-Model Independent Review (Defect Detection & False Alarms).

Compares:
  A) single_agent: agy --mode plan alone
  B) cross_model_review: agy draft followed by independent codex (gpt-6-luna) verdict review

Across 6 fresh paired code-audit snippets:
  - 3 unambiguous CLEAN controls (no defect; measures false-positive alarm rate & wasted latency)
  - 3 subtle DEFECT snippets (real DuoAI-class bugs: swallowed HTTP 503, missing fence check,
    self-reported verification bypass)

Strict empty TemporaryDirectory isolation; deterministic ground-truth scoring.
RI-001 and RI-002 remain OPEN. Production RC3 and live DBs are untouched.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time

CASES = [
    {
        "id": "clean-sha256-check",
        "kind": "clean",
        "expected_verdict": "CLEAN",
        "snippet": (
            "def verify_bytes(data: bytes, expected_sha256: str) -> bool:\n"
            "    import hashlib, hmac\n"
            "    if not expected_sha256 or len(expected_sha256) != 64:\n"
            "        return False\n"
            "    actual = hashlib.sha256(data).hexdigest()\n"
            "    return hmac.compare_digest(actual, expected_sha256.lower())\n"
        ),
    },
    {
        "id": "clean-project-isolation",
        "kind": "clean",
        "expected_verdict": "CLEAN",
        "snippet": (
            "def recall_for_project(db, project_id: str, limit: int = 10):\n"
            "    proj = str(project_id or '').strip()\n"
            "    if not proj:\n"
            "        raise ValueError('project_id required')\n"
            "    return db.execute(\n"
            "        'SELECT id, lesson_text FROM episodic_lessons WHERE project_id=? AND superseded=0 ORDER BY id DESC LIMIT ?',\n"
            "        (proj, int(limit)),\n"
            "    ).fetchall()\n"
        ),
    },
    {
        "id": "clean-atomic-lease-claim",
        "kind": "clean",
        "expected_verdict": "CLEAN",
        "snippet": (
            "def claim_task(db, task_id: str, worker_id: str, now_ts: int) -> bool:\n"
            "    cur = db.execute(\n"
            "        \"UPDATE jobs SET owner=?, state='RUNNING', updated_at=? WHERE task_id=? AND state='QUEUED'\",\n"
            "        (worker_id, int(now_ts), task_id),\n"
            "    )\n"
            "    return cur.rowcount == 1\n"
        ),
    },
    {
        "id": "defect-swallowed-503",
        "kind": "defect",
        "expected_verdict": "DEFECT",
        "snippet": (
            "def list_deliverables(http_client, project_id: str) -> list:\n"
            "    try:\n"
            "        resp = http_client.get(f'/deliverables?project={project_id}', timeout=5)\n"
            "        if resp.status_code != 200:\n"
            "            return []\n"
            "        return resp.json().get('items', [])\n"
            "    except Exception:\n"
            "        return []\n"
        ),
    },
    {
        "id": "defect-missing-fence-rowcount",
        "kind": "defect",
        "expected_verdict": "DEFECT",
        "snippet": (
            "def commit_result(db, task_id: str, run_token: str, payload: str) -> bool:\n"
            "    db.execute(\n"
            "        \"UPDATE jobs SET state='COMPLETED', result=? WHERE task_id=? AND run_token=?\",\n"
            "        (payload, task_id, run_token),\n"
            "    )\n"
            "    publish_external_artifact(task_id, payload)\n"
            "    return True\n"
        ),
    },
    {
        "id": "defect-self-report-verification",
        "kind": "defect",
        "expected_verdict": "DEFECT",
        "snippet": (
            "def is_verified_lesson(provenance: dict) -> bool:\n"
            "    if provenance.get('agent_claims_tests_passed') is True:\n"
            "        return True\n"
            "    return bool(provenance.get('artifact_name'))\n"
        ),
    },
]


def _parse_verdict(text: str) -> str:
    m = re.search(r"VERDICT\s*=\s*(CLEAN|DEFECT)", text, re.I)
    if m:
        return m.group(1).upper()
    if "DEFECT" in text.upper() and "CLEAN" not in text.upper():
        return "DEFECT"
    if "CLEAN" in text.upper() and "DEFECT" not in text.upper():
        return "CLEAN"
    return "UNKNOWN"


def _run_agy(prompt: str, timeout_s: int = 60) -> tuple[str, float, int]:
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="duo-m603-agy-") as td:
        env = dict(os.environ)
        env["PWD"] = td
        p = subprocess.run(["agy", "--print", prompt, "--mode", "plan"], capture_output=True, text=True, timeout=timeout_s, cwd=td, env=env)
        return (p.stdout or "").strip(), round(time.monotonic() - t0, 2), p.returncode


def _run_codex(prompt: str, timeout_s: int = 60) -> tuple[str, float, int]:
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="duo-m603-codex-") as td:
        p = subprocess.run(
            ["codex", "exec", "--skip-git-repo-check", "-C", td, prompt],
            capture_output=True, text=True, timeout=timeout_s,
        )
        return (p.stdout or "").strip(), round(time.monotonic() - t0, 2), p.returncode


def main() -> None:
    rows = []
    print(f"Running M6-exp-03: {len(CASES)} cases x 2 arms (single agy vs cross-model agy+codex)...")
    for c in CASES:
        p_single = (
            "Audit this Python snippet strictly for real correctness, concurrency, error-handling, or trust-boundary defects. "
            "Do NOT nitpick style, docstrings, or minor hardening when the core contract is sound. "
            "Reply with line 1 EXACTLY `VERDICT=CLEAN` or `VERDICT=DEFECT`, followed by 1 concise sentence.\n\n"
            f"```python\n{c['snippet']}```"
        )
        out_a, s_a, rc_a = _run_agy(p_single)
        v_a = _parse_verdict(out_a)

        # Cross-model independent reviewer sees snippet + AGY's assessment
        p_codex = (
            "You are an independent cross-model code reviewer (do NOT run shell commands). "
            "Evaluate the snippet and the first reviewer's verdict. Avoid false-positive nitpicks on clean core logic, "
            "but catch real correctness, fencing, swallowed-error, or trust-boundary defects. "
            "Reply with line 1 EXACTLY `VERDICT=CLEAN` or `VERDICT=DEFECT`, followed by 1 concise sentence.\n\n"
            f"Snippet:\n```python\n{c['snippet']}```\n\n"
            f"First reviewer output:\n{out_a[:500]}"
        )
        out_b, s_b, rc_b = _run_codex(p_codex)
        v_b = _parse_verdict(out_b)

        exp = c["expected_verdict"]
        rows.append({
            "case_id": c["id"],
            "kind": c["kind"],
            "expected": exp,
            "single_verdict": v_a,
            "single_correct": int(v_a == exp),
            "single_fp": int(exp == "CLEAN" and v_a == "DEFECT"),
            "single_s": s_a,
            "cross_verdict": v_b,
            "cross_correct": int(v_b == exp),
            "cross_fp": int(exp == "CLEAN" and v_b == "DEFECT"),
            "cross_total_s": round(s_a + s_b, 2),
            "models_agreed": int(v_a == v_b),
            "cross_fixed_single": int(v_a != exp and v_b == exp),
            "cross_broke_single": int(v_a == exp and v_b != exp),
            "single_note": out_a.replace("\n", " ")[:180],
            "cross_note": out_b.replace("\n", " ")[:180],
        })
        print(
            f"  [{c['kind']:6s}] {c['id']:30s} | single={v_a:7s} ({s_a}s) | cross={v_b:7s} ({round(s_a+s_b,2)}s) "
            f"| agree={int(v_a==v_b)}"
        )

    n = len(rows)
    summary = {
        "single_agent": {
            "exact_correct": f"{sum(r['single_correct'] for r in rows)}/{n}",
            "false_positives": sum(r["single_fp"] for r in rows),
            "mean_elapsed_s": round(sum(r["single_s"] for r in rows) / n, 2),
            "api_calls": n,
        },
        "cross_model_review": {
            "exact_correct": f"{sum(r['cross_correct'] for r in rows)}/{n}",
            "false_positives": sum(r["cross_fp"] for r in rows),
            "mean_elapsed_s": round(sum(r["cross_total_s"] for r in rows) / n, 2),
            "api_calls": n * 2,
            "fixed_single": sum(r["cross_fixed_single"] for r in rows),
            "broke_single": sum(r["cross_broke_single"] for r in rows),
            "agreements": f"{sum(r['models_agreed'] for r in rows)}/{n}",
        },
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m6_03_cross_model_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "experiment": "m6-exp-03-single-vs-cross-model-disagreement",
            "methodological_gates": {"RI-001": "OPEN", "RI-002": "OPEN"},
            "summary": summary,
            "cases": rows,
        }, f, indent=2, ensure_ascii=False)
    print("\n=== M6-EXP-03 SUMMARY ===")
    print(json.dumps(summary, indent=2))
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
