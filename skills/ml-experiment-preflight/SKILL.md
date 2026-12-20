---
name: ml-experiment-preflight
description: Plan and execute efficient, reproducible ML, deep learning, and reinforcement learning experiments with adaptive preflight, data isolation, bounded budgets, safe GPU/job orchestration, failure-driven iteration, and evidence-based checkpoint promotion. Use for training, data collection, ablations, validation regressions, sim-to-real or train-to-eval gaps, long-running remote jobs, and model acceptance or deployment evaluation.
---

# ML Experiment Preflight

Maximize trustworthy research progress per unit of compute and time. Prefer the smallest decisive experiment, reuse existing infrastructure and evidence, and scale only promising candidates.

## 1. Establish a compact experiment contract

Inspect project instructions, existing launch/evaluation scripts, active jobs, baseline, and prior results before proposing a run. Reuse OpenSpec or existing experiment records instead of duplicating them. For planning-only requests, deliver a contract and commands, not an unsolicited execution.

Record the following before an expensive run, using an existing config or lightweight record:

- Run ID, baseline/parent, hypothesis, experiment mode and exact change(s).
- Data/simulator version, training seeds and splits, validation seeds/split, and sealed holdout protocol. Prevent overlap and leakage (including groups, trajectories, time, or scenarios as appropriate). Distinguish training seeds from evaluation seeds.
- Primary metric/direction, minimum meaningful improvement, safety constraints, evaluation budget, uncertainty method and tie-breakers. Define whether a claim is exploratory or confirmatory.
- Maximum steps/episodes/time/compute, retries, checkpoint interval, stop conditions, and target deployment device. Infer reasonable bounded limits from approved scope when clear; ask only if expensive execution would exceed or lacks authorization.
- Fingerprints of frozen evaluation scripts, environment/configuration, dataset manifest and relevant code/dependency versions. Use SHA-256 for immutable targets. Record Git revision and relevant uncommitted diff if applicable.

Never alter a frozen evaluator, test seeds, or acceptance criteria merely to improve a reported score. If a genuine defect requires changing the protocol, version it, disclose the change, and rerun the baseline comparably.

## 2. Choose the experiment mode

| Mode | Purpose and allowed changes |
|---|---|
| Smoke | Tiny, disposable execution to establish correctness or benchmark feasibility. No performance/promotion claims. |
| Diagnostic | Test one primary factor against a comparable baseline; bundle only necessary dependent fixes and disclose them. |
| Sprint | Under a deadline, combine 2–3 justified, compatible changes; evaluate combined effectiveness without claiming individual causality. |
| Confirmatory | Freeze method and selection rule; evaluate repeatability using independently trained seeds and a predeclared confirmation protocol. |

Prefer diagnostics when attribution matters; allow sprint when wall-clock constraints favor it. Skip unnecessary intermediate stages when valid evidence already exists. Report null, failed, or inconclusive results, not only successes.

## 3. Right-size preflight before expensive execution

Always check run ownership, budget, output path, resource availability, and current relevant fingerprints. Reuse successful probes only when their relevant dependencies and runtime still match; invalidate stale evidence. Do not launch while a required probe fails.

| Level | When | Required checks |
|---|---|---|
| L0 Quick | Unchanged verified runtime/data/code path; parameter-only change that does not invalidate probes | Check parameter validity, baseline/protocol match, resource estimate, run identity, and required cached checks. |
| L1 Targeted | Changed model, observation, reward, loss, optimizer path, collection or evaluation logic | L0 plus probes of affected interfaces and short end-to-end smoke test. |
| L2 Full | New project/host/runtime/data source, changed dependencies or deployment target, unverifiable preflight evidence | Check executable/environment, dependency/device compatibility, data integrity/splits, actual inputs, smoke train/save/load/evaluate, and target-device inference. |

For actual input probes, inspect a real batch or observation: shapes, dtype, finite values, range, variance, and relevant label/action/value distributions. For visual inputs sample multiple frames/scenarios to detect constant/all-zero images or incorrect normalization. For RL verify reset/step, reward, terminated vs truncated, action bounds, and train/eval wrapper consistency. For changed training paths test forward, backward, optimizer update, checkpoint write and fresh evaluation load; use the equivalent checks for non-gradient methods. Never mistake a smoke test for valid training evidence.

## 4. Execute safely and efficiently

- Verify actual execution capabilities, host, workdir, interpreter, framework and device. Use CPU for CPU-bound work and GPU where measured/needed; respect device assignments from containers/schedulers. Verify visible GPU and memory using nvidia-smi and the framework when relevant. Set CUDA_VISIBLE_DEVICES before framework initialization only if managing device assignment directly. Scope CPU-only overrides to worker entrypoints.
- Discover active runs and resource owners. Stop only a verified, authorized, superseded job belonging to this experiment; save a recoverable checkpoint if feasible. Do not use broad process kills, terminate unrelated jobs, or overwrite an active run. Queue or resize work when resources are insufficient.
- Use the existing orchestrator if available. Otherwise run unmanaged long remote commands in a unique named tmux session with persistent logs. For manual remote deployment offer one self-contained, directly executable block: bounded ownership-aware cleanup if needed, quoted heredoc if creating files, environment activation/assignment, preflight, launch, and status/log instructions. Avoid inline shell comments in user-facing copy-paste commands. Read [remote execution patterns](references/remote-execution.md) when writing such a block.
- Preserve unique output locations and reliable exit status through log pipelines. Emit completion status and summary metrics only after checking return codes and expected artifacts. Report FAILED separately from COMPLETE.
- Save atomic checkpoints and verify resumption where feasible. Preserve model, optimizer, step, RNG, normalization and algorithm-specific state (replay/target nets, etc.) required for faithful resumption. Label weights-only restarts as warm starts, not exact resumes. Resume compatible interrupted runs instead of restarting by default.
- Keep a lightweight record of run status, evidence, metrics, resource consumption, config/fingerprints, artifact/log locations and reason for failure. Reuse the project's registry or a small manifest; introduce infrastructure when measurable benefits justify its cost. Check equivalent completed/in-flight runs before launch; intentional independent replicates are not duplicates.

## 5. Diagnose and iterate within budget

Use the loop: observed mistake → failure cluster → testable hypothesis → smallest discriminating experiment → evidence → decision.

Inspect validation errors/rollouts, loss and metric curves, action/prediction distributions, data quality, label/reward contradictions, and distribution shift as relevant. Quantify failure clusters and prioritize their likely impact. Do not inspect holdout examples for tuning. Use [evaluation and RL patterns](references/evaluation.md) for statistical gates, RL-specific diagnostics, and split design.

Predeclare stop rules with warm-up and noise tolerance. Stop/repair on invalid data, non-finite values, irrecoverable errors, or exhausted budget; use bounded retries only for transient failures. Investigate OOM or deterministic failure before retrying. Early-stop unpromising runs only with appropriate metric windows and comparable budgets. Keep failure evidence and rejected hypotheses; avoid repeated blind hyperparameter sweeps.

Within authorized scope and resources, proceed autonomously from hypothesis through evaluation and next decision. Do not require manual approval for each phase. Pause for scope/budget expansion, destructive or irreversible changes, changes to frozen requirements, safety-critical physical actions, or unavailable permissions/evidence. Follow project constraints and existing resource scheduler; do not duplicate OpenSpec or Ponytail responsibilities. Prefer reversible changes; simplicity is a preference, not a restriction. Permit justified refactoring, dependencies, parallelism and infrastructure when expected research or reliability gains exceed implementation and maintenance costs. Record rationale, tests and rollback.

## 6. Select, confirm, promote

- Select checkpoints on validation using the predeclared rule. Compare baseline and candidate under identical evaluation protocol, matched scenario seeds when appropriate, and comparable budget. Record training and evaluation sample counts separately.
- Require the minimum meaningful improvement and all safety/compatibility constraints, not just a positive point estimate or best episode. Quantify uncertainty; use independent training seeds for reproducibility claims when feasible. If evidence is insufficient, label the result provisional or inconclusive and retain baseline.
- Confirm the locked candidate on independent confirmation data/seeds if the validation set was heavily reused. Do not silently use confirmation/holdout failures to select another checkpoint.
- Verify target-device inference, loadability, frozen SHA-256 targets, artifact identity, and applicable acceptance tests. Preserve the old baseline and a rollback path. Promote only after all declared gates pass.
- Evaluate the sealed holdout only after checkpoint, method and reporting protocol are locked. Report the actual result even when unfavorable. If further tuning uses holdout information, retire that holdout from independent status and establish a new untouched test before making fresh unbiased claims. Do not relabel failed holdouts as validation to hide results.
- Distinguish a submission/demo requirement (e.g., three consecutive successes) from generalization evidence. Do not claim statistical reliability from a short demo.

## 7. Report only what is supported

Use a concise summary: hypothesis/change → run status and budget → baseline vs candidate metrics with denominators and uncertainty → gate verdict → next action. Distinguish planned, launched, running, failed, completed and independently verified. Never invent shell access, GPU execution, metrics, artifacts or permissions. If unable to run, give tested-where-possible commands and explicitly state what remains unverified.

## 8. Duo dual-host integration

When Duo is present, read its architecture contract and actual host configuration. The controller owns scheduling, budgets and event deduplication; this skill owns experimental design and evidence. Never independently launch a duplicate job or override a GPU assignment. Use Launch → Watch → Wake: return run ID and status path after submission; do not block an AI CLI waiting for training. Watch is read-only and token-free; Wake analyzes terminal evidence once. Treat offline hosts as unknown, not failed. Verify host-side resource locks and ownership before launch. Reuse the existing registry and status protocol. If the installed engine lacks a required capability, report the gap and use an explicitly authorized safe fallback, not a fictional implementation.
