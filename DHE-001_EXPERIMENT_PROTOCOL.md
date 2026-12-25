# DHE-001 — Duo Harness Evaluation Protocol

## 1. Objective
Evaluate whether DuoAI's Harness materially improves real-world task completion, recovery latency, duplicate work, and artifact integrity under controlled execution-host/worker disconnection failure.

- **Scope:** General-purpose checkpoint/recovery evaluation using a reproducible 10-step checkpointable numeric workload as the first screening harness (no SUMO-specific routing or hardcoded recovery workflows).
- **Host Scope Disclosure:** Host B (`rtx4060-worker`) is currently offline (>4 days standby). Therefore this screening run executes **isolated logical-worker fault injection on Host A** and is explicitly distinguished from genuine cross-host physical acceptance.

## 2. Experimental Design (Applying RI-001 & RI-002)
- **Sample size:** `n = 10` paired screening cases (`case_id = 0..9`). Sealed final acceptance seeds are held out and never tuned against.
- **Independent RNG Streams (RI-001 fix):** Each `(condition, case_id)` derives its own seed via `SHA-256("DHE001|" + condition + "|" + str(case_id) + "|20261225")` — eliminating shared-RNG trajectory confounds across conditions while keeping the workload input seed matched per case.
- **Matched Fault Injection:** For `baseline` and `candidate`, a real child worker subprocess is terminated with `SIGKILL` immediately after verified checkpoint commit at step `5` (0-indexed: steps `0..4` committed).
- **Conditions:**
  1. `control`: Uninterrupted execution of steps `0..9`. Establishes reference `summary.json` & `metrics.csv` SHA-256.
  2. `baseline`: Worker disconnect at step `5`, recovered by naive full restart from step `0` (existing non-checkpointed retry behavior).
  3. `candidate`: Worker disconnect at step `5`, recovered by **integrity-verified checkpoint resume** (verifies checkpoint SHA-256, resumes strictly at `next_step = last_committed_step + 1`, enforces idempotent step commits to prevent duplicate work).

## 3. Metrics & Acceptance Gates
- **Verified Task Completion:** Final `summary.json` and `metrics.csv` SHA-256 match `control` identically.
- **Duplicate Work:** Count of steps executed more than once (`0` target for `candidate`).
- **Recovery Correctness & Latency:** Time from `SIGKILL` detection to first resumed step commit.
- **Human Interventions / Authorization Violations:** Target `0`.
- **Artifact Delivery:** Verified file bytes & SHA-256 recorded in `evals/DHE-001_RAW_RESULTS.json`.
