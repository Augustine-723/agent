---
name: research-hypothesis
description: Run a reproducible scientific experiment workflow inside Orca using the duo-research MCP server (Hypothesis -> Preflight -> Exclusive Lease Dispatch -> Deterministic Watch -> Artifact Verify -> Evaluate -> Reconcile).
---

# Research Hypothesis & Experiment Workflow (Orca-Native)

Use Orca's native capabilities for Git, worktrees, terminals, agents, and scheduling.
Use the `duo-research` MCP server only for specialized scientific capabilities:

1. **Check status:** Call `research_status(project_id)` to verify `mode == "managed"` (never mutate `read_only` projects such as `final_cc_2026`).
2. **Record hypothesis:** Call `research_hypothesis(project_id, statement, rationale, stage="proposed")`.
3. **Preflight:** Call `research_preflight(project_id, workdir, frozen, artifacts, device, timeout_s)`. Do not dispatch if `ready` is `false`.
4. **Dispatch:** Call `research_dispatch(run_id, profile)` once with a stable `run_id`.
5. **Observe without LLM polling:** Schedule or call `research_watch(topic)` deterministically.
6. **Reconcile on disconnect/restart:** Call `research_reconcile(run_id)` instead of retrying blindly. Never relaunch an ambiguous run without verifying `boot_id` and `lease_token`.
7. **Verify artifacts:** Call `research_verify_artifact(run_id, name)` before trusting any output file.
8. **Evaluate & decide next step:** Call `research_evaluate(baseline, candidate, op, min_delta)` and record evidence back into memory.
