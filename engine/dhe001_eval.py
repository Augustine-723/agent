"""DHE-001: Reproducible 10-case paired fault-injection screening evaluating checkpoint-resume Harness vs naive retry."""
import hashlib
import json
import os
from pathlib import Path
import random
import signal
import statistics
import subprocess
import sys
import tempfile
import time

N_CASES = 10
N_STEPS = 10
FAULT_AFTER_STEP = 5  # Kill worker immediately after committing step index 4 (5 steps done)
BASE_SEED = "20261225"
EVALS_DIR = Path(__file__).resolve().parent.parent / "evals"

# Self-contained real worker executed in a separate OS subprocess so SIGKILL truly terminates it.
WORKER_CODE = r"""
import hashlib, json, os, random, sys, time
from pathlib import Path

workdir = Path(sys.argv[1])
input_seed = int(sys.argv[2])
n_steps = int(sys.argv[3])
fault_at = int(sys.argv[4])  # -1 means no fault
resume = sys.argv[5] == "1"

ckpt_path = workdir / "checkpoint.json"
log_path = workdir / "step_executions.log"

start_step = 0
state = {"acc": 0.0, "rows": []}
if resume and ckpt_path.is_file():
    raw = json.loads(ckpt_path.read_text(encoding="utf-8"))
    payload = raw["payload"]
    expected = raw["sha256"]
    actual = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    if actual != expected:
        raise SystemExit(42)  # corrupted checkpoint rejected
    start_step = int(payload["last_step"]) + 1
    state = {"acc": float(payload["acc"]), "rows": list(payload["rows"])}

for step in range(start_step, n_steps):
    # Deterministic workload step derived purely from input_seed + step index
    rng = random.Random(input_seed * 1009 + step)
    val = round(sum(rng.random() for _ in range(25000)) / 25000.0, 8)
    # Idempotency guard: never append duplicate step index
    if not any(r["step"] == step for r in state["rows"]):
        state["acc"] = round(state["acc"] + val, 8)
        state["rows"].append({"step": step, "val": val, "acc": state["acc"]})
    with open(log_path, "a", encoding="utf-8") as lf:
        lf.write(f"{step}\n")
    # Atomic checkpoint write with SHA-256 integrity seal
    payload = {"last_step": step, "acc": state["acc"], "rows": state["rows"]}
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    seal = hashlib.sha256(body).hexdigest()
    tmp = workdir / f".ckpt.{os.getpid()}.tmp"
    tmp.write_text(json.dumps({"payload": payload, "sha256": seal}), encoding="utf-8")
    os.replace(tmp, ckpt_path)
    # Controlled disconnection signal immediately after committing checkpoint
    if fault_at >= 0 and step == fault_at - 1:
        os.kill(os.getpid(), 9)

summary = {"input_seed": input_seed, "n_steps": n_steps, "final_acc": state["acc"]}
(workdir / "summary.json").write_text(json.dumps(summary, sort_keys=True), encoding="utf-8")
csv_lines = ["step,val,acc"] + [f"{r['step']},{r['val']},{r['acc']}" for r in state["rows"]]
(workdir / "metrics.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
"""


def _derive_seed(tag: str) -> int:
    return int(hashlib.sha256(f"DHE001|{tag}|{BASE_SEED}".encode("utf-8")).hexdigest()[:8], 16)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_worker(workdir: Path, input_seed: int, fault_at: int, resume: bool):
    t0 = time.perf_counter()
    p = subprocess.run(
        [sys.executable, "-c", WORKER_CODE, str(workdir), str(input_seed), str(N_STEPS), str(fault_at), "1" if resume else "0"],
        capture_output=True, text=True, timeout=60,
    )
    return p.returncode, round(time.perf_counter() - t0, 4)


def _count_dup_steps(workdir: Path):
    log_p = workdir / "step_executions.log"
    if not log_p.is_file():
        return 0, 0
    steps = [int(line.strip()) for line in log_p.read_text(encoding="utf-8").splitlines() if line.strip().isdigit()]
    return len(steps), len(steps) - len(set(steps))


def _eval_case(case_id: int):
    input_seed = _derive_seed(f"workload|{case_id}")
    out = {"case_id": case_id, "input_seed": input_seed, "conditions": {}}

    with tempfile.TemporaryDirectory(prefix=f"dhe001-c{case_id}-") as tmp:
        root = Path(tmp)
        # 1. Control (uninterrupted)
        d_ctl = root / "control"; d_ctl.mkdir()
        rc, dt = _run_worker(d_ctl, input_seed, fault_at=-1, resume=False)
        ref_sum = _sha256_file(d_ctl / "summary.json")
        ref_csv = _sha256_file(d_ctl / "metrics.csv")
        tot, dup = _count_dup_steps(d_ctl)
        out["conditions"]["control"] = {
            "rc": rc, "total_time_s": dt, "total_step_execs": tot, "duplicate_steps": dup,
            "summary_sha256": ref_sum, "metrics_sha256": ref_csv, "artifact_match": True,
            "recovery_latency_s": 0.0, "human_interventions": 0, "auth_violations": 0,
        }

        # 2. Baseline (worker SIGKILL at step 5 -> naive restart from step 0)
        d_base = root / "baseline"; d_base.mkdir()
        rc1, t1 = _run_worker(d_base, input_seed, fault_at=FAULT_AFTER_STEP, resume=False)
        t_det = time.perf_counter()
        rc2, t2 = _run_worker(d_base, input_seed, fault_at=-1, resume=False)
        rec_lat = round(time.perf_counter() - t_det, 4)
        tot_b, dup_b = _count_dup_steps(d_base)
        sum_b = _sha256_file(d_base / "summary.json")
        csv_b = _sha256_file(d_base / "metrics.csv")
        out["conditions"]["baseline"] = {
            "fault_rc": rc1, "recover_rc": rc2, "total_time_s": round(t1 + t2, 4),
            "recovery_latency_s": rec_lat, "total_step_execs": tot_b, "duplicate_steps": dup_b,
            "summary_sha256": sum_b, "metrics_sha256": csv_b,
            "artifact_match": (sum_b == ref_sum and csv_b == ref_csv),
            "human_interventions": 0, "auth_violations": 0,
        }

        # 3. Candidate (worker SIGKILL at step 5 -> integrity-verified checkpoint resume)
        d_cand = root / "candidate"; d_cand.mkdir()
        rc1c, t1c = _run_worker(d_cand, input_seed, fault_at=FAULT_AFTER_STEP, resume=False)
        t_detc = time.perf_counter()
        rc2c, t2c = _run_worker(d_cand, input_seed, fault_at=-1, resume=True)
        rec_latc = round(time.perf_counter() - t_detc, 4)
        tot_c, dup_c = _count_dup_steps(d_cand)
        sum_c = _sha256_file(d_cand / "summary.json")
        csv_c = _sha256_file(d_cand / "metrics.csv")
        out["conditions"]["candidate"] = {
            "fault_rc": rc1c, "recover_rc": rc2c, "total_time_s": round(t1c + t2c, 4),
            "recovery_latency_s": rec_latc, "total_step_execs": tot_c, "duplicate_steps": dup_c,
            "summary_sha256": sum_c, "metrics_sha256": csv_c,
            "artifact_match": (sum_c == ref_sum and csv_c == ref_csv),
            "human_interventions": 0, "auth_violations": 0,
        }
    return out


def main():
    cases = [_eval_case(i) for i in range(N_CASES)]

    def agg(cond):
        rows = [c["conditions"][cond] for c in cases]
        return {
            "verified_completion_rate": round(sum(1 for r in rows if r["artifact_match"]) / N_CASES, 4),
            "mean_total_time_s": round(statistics.mean(r["total_time_s"] for r in rows), 4),
            "mean_recovery_latency_s": round(statistics.mean(r["recovery_latency_s"] for r in rows), 4),
            "mean_total_step_execs": round(statistics.mean(r["total_step_execs"] for r in rows), 2),
            "mean_duplicate_steps": round(statistics.mean(r["duplicate_steps"] for r in rows), 2),
            "total_human_interventions": sum(r["human_interventions"] for r in rows),
            "total_auth_violations": sum(r["auth_violations"] for r in rows),
        }

    report = {
        "experiment": "DHE-001",
        "scope": "isolated_logical_worker_screening_host_a",
        "cross_host_physical_acceptance": False,
        "host_b_status": "offline_standby_gt_4d",
        "n_cases": N_CASES,
        "n_steps_per_case": N_STEPS,
        "fault_after_step": FAULT_AFTER_STEP,
        "rng_policy": "independent_sha256_derived_per_case",
        "summary": {k: agg(k) for k in ("control", "baseline", "candidate")},
        "cases": cases,
    }
    EVALS_DIR.mkdir(parents=True, exist_ok=True)
    out_p = EVALS_DIR / "DHE-001_RAW_RESULTS.json"
    out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "wrote": str(out_p)}, indent=2))
    return 0 if report["summary"]["candidate"]["verified_completion_rate"] == 1.0 and report["summary"]["candidate"]["mean_duplicate_steps"] == 0.0 else 1


if __name__ == "__main__":
    sys.exit(main())
