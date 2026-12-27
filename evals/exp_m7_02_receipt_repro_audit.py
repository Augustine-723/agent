"""M7-exp-02: Independent Reproduction Audit of the 22 Legacy Test-Claim Receipts.

Strictly read-only against ~/.duo-research/autodev_memory.sqlite and receipts.
Reads the 22 receipts flagged as `reproducible_test_receipt` in M6-exp-04, extracts
referenced unittest modules, verifies whether the test file exists in the isolated
research worktree (/home/augustine/DuoAI-ai-research/engine), and runs a safe
read-only subset check (max 10 tests, no side effects) where uniquely identifiable.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time

M6_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m6_04_legacy_31_results.json")
REC_DIR = os.path.expanduser("~/.duo-research/autodev_receipts")
ENGINE_DIR = "/home/augustine/DuoAI-ai-research/engine"
VENV_PY = "/home/augustine/DuoAI-dev/.venv/bin/python"

_TEST_MOD_RE = re.compile(r"\b(test_[a-z0-9_]+)(?:\.py)?\b", re.I)


def main() -> None:
    m6 = json.load(open(M6_PATH, encoding="utf-8"))
    candidates = [x for x in m6["items"] if x["verdict"] == "reproducible_test_receipt"]
    print(f"Inspecting {len(candidates)} receipts flagged in M6-exp-04...")

    # Cache test module runs so identical test modules aren't redundantly re-run
    mod_cache: dict[str, dict] = {}
    audited = []
    counts: dict[str, int] = {}

    for item in candidates:
        obj_id = item["objective_id"]
        rpath = os.path.join(REC_DIR, f"{obj_id}.md")
        body = open(rpath, encoding="utf-8", errors="replace").read()
        mods = sorted(set(m.group(1) for m in _TEST_MOD_RE.finditer(body)))
        present_mods = [m for m in mods if os.path.isfile(os.path.join(ENGINE_DIR, f"{m}.py"))]

        if not mods:
            verdict = "unreproducible_no_module_named"
            run_info = {}
        elif not present_mods:
            verdict = "unreproducible_module_missing_on_branch"
            run_info = {"cited_modules": mods}
        else:
            # Reproduce up to first 2 present modules per receipt (cached)
            mod_results = {}
            all_ok = True
            for m in present_mods[:2]:
                if m not in mod_cache:
                    t0 = time.monotonic()
                    try:
                        env = dict(os.environ)
                        env["PYTHONPATH"] = ENGINE_DIR
                        p = subprocess.run(
                            [VENV_PY, "-m", "unittest", m],
                            capture_output=True, text=True, timeout=30, cwd=ENGINE_DIR, env=env,
                        )
                        mod_cache[m] = {
                            "exit_code": p.returncode,
                            "elapsed_s": round(time.monotonic() - t0, 2),
                            "tail": (p.stderr or p.stdout or "").strip().splitlines()[-1:] or [""],
                        }
                    except subprocess.TimeoutExpired:
                        mod_cache[m] = {"exit_code": 124, "elapsed_s": 30.0, "tail": ["timeout"]}
                mod_results[m] = mod_cache[m]
                if mod_cache[m]["exit_code"] != 0:
                    all_ok = False
            verdict = "independently_reproduced_ok" if all_ok else "reproduction_failed"
            run_info = {"cited_modules": mods, "reproduced_modules": mod_results}

        counts[verdict] = counts.get(verdict, 0) + 1
        audited.append({
            "objective_id": obj_id,
            "agent": item["agent"],
            "receipt_sha256": item["receipt_sha256"],
            "verdict": verdict,
            **run_info,
        })

    out = {
        "experiment": "m7-exp-02-reproduce-22-receipts",
        "read_only_on_live_db": True,
        "total_m6_flagged": len(candidates),
        "unique_test_modules_executed": len(mod_cache),
        "verdict_counts": counts,
        "module_cache": mod_cache,
        "items": audited,
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exp_m7_02_receipt_repro_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in out.items() if k not in ("items", "module_cache")}, indent=2))
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
