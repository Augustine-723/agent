---
name: autonomous-research
description: Run an end-to-end autonomous scientific research cycle inside Orca (DRL, SUMO, robotics, ML) combining hypotheses, ML preflight, multi-agent critique, exclusive GPU leases, deterministic watching, paired-CI statistical validation, and persistent memory handoff.
---

# Autonomous Scientific Research Workflow (Orca-Native)

Use **Orca** as the sole UI, agent runtime, workspace manager, Git interface, and automation scheduler.
Use the registered **MCP servers** (`duo-research`, `duo-memory`) for specialized scientific operations:

1. **Restore context:** Call `duo-memory.memory_resume()` and `duo-research.research_status(project_id)`. Never mutate `read_only` projects (e.g., `final_cc_2026`).
2. **Gather context & literature:** Use Orca's native search/repo tools plus `duo-research.research_memory_search(project_id, query)`.
3. **Formulate hypothesis & experiment design:** Define fixed evaluation seeds, held-out split, `min_delta`, and explicit promotion criteria. Record via `research_hypothesis(project_id, statement, rationale, stage)`.
4. **Multi-agent review (when stakes justify):** Delegate independent critique across authorized Codex / Gemini / Claude agents using Orca's native agents/sessions. Resolve disagreements using source or experimental evidence.
5. **Preflight gate:** Call `research_preflight(project_id, workdir, frozen, artifacts, device, timeout_s)`. Abort dispatch if `ready` is `false`.
6. **Execute with exclusive lease:** Call `research_dispatch(run_id, profile)` once with a stable `run_id` (`boot_id` + `lease_token` + `fcntl` physical GPU lock).
7. **Observe without LLM polling:** Call/schedule `research_watch(topic)` deterministically. On disconnect or controller restart, call `research_reconcile(run_id)` — **never relaunch an uncertain workload**.
8. **Verify artifacts:** Call `research_verify_artifact(run_id, name)` for every required checkpoint/summary.
9. **Statistical validation:** Call `research_evaluate(baseline_seeds=..., candidate_seeds=..., op=..., min_delta=...)`. Promote **only** on `PROMOTE` (95% paired CI strictly beyond `min_delta`). Treat `INSUFFICIENT_EVIDENCE` honestly.
10. **Iterate & document:** Persist verified findings and next hypothesis via `duo-memory.memory_handoff(...)`.
