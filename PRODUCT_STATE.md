# DuoAI — Durable Product State Checkpoint

- **Production Baseline (FROZEN):** `release/duo-autonomy-rc1 @ 22685a4` (`duo-engine.service` on `127.0.0.1:18747`, `duo-scheduler.timer` 60s, `duo-luna.timer` 60s)
- **Live Discord Companion:** `duo-discord-companion.service` (`active`, `enabled`) connected to `http://127.0.0.1:18747/runtime19`, channel `1583090422375252018`, owner `880833747887460402`
- **Development Branch:** `feat/semantic-decision-core` (isolated; zero production code changes)

## Verified Capabilities
- **Bidirectional Discord Companion** (`engine/discord_companion.py`, `engine/discord_live_bot.py`):
  - Fail-closed owner & private channel allowlist (`allow_dm=False`).
  - Zero arbitrary shell access; routes to canonical `/runtime19` HTTP API (no SQLite lock contention with `studio.sqlite`).
  - Restart-safe atomic `SQLiteApprovalStore`, `SQLiteMessageDedup`, and `SQLiteWatchedTasks`.
  - Automatic terminal result delivery + safe file attachments (filtered by `runtime19._safe_deliverable_name()`, capped at 8 MB, `AllowedMentions.none()`).
- **Project-Isolated Episodic Memory** (`engine/experience_memory_bridge.py`):
  - Idempotent ingestion from `dispatch17` (verified on read-only copy of 6 real production records).
  - Strict `project_id` isolation, secret redaction, and non-destructive correction (`mark_superseded`).
- **Balanced Routing Audit** (`engine/hybrid_fastpath_audit.py`):
  - Routine controls: `100%` (`8/8`); adversarial edge cases: `31.25%` (`5/16`).
- **Multi-Model Collaborative Intelligence** (`peer181.py`, `director18.py`, `arena14.py`):
  - Existing suites: **31/31 passed** in `4.253s`.
  - Live CLI probes: `codex` (GPT, read-only) **LIVE (`4.27s`)**, `agy` (Gemini, `-p`) **LIVE (`3.57s`)**, `claude` **MISSING on `PATH`** (tracked discrepancy: `runtime19.discover_models()` reports `claude.installed=true`).
  - Live GPT→Gemini peer-review exchange verified (`codex` `6.15s` → `agy` `8.83s`): Gemini refined GPT's local DB assumption and proposed a barrier-synchronized SQLite concurrency test (now added & passing: 6 concurrent threads, exactly 1 wins).
- **Dual-Host Orchestration & Real Discord Task `98a28451` Evaluation**:
  - `test_dual_host15`: **8/8 passed** (GPU lock conflict, cross-process kernel lock, disconnect recovery, workload placement, wake ack).
  - Live state (from read-only task `98a28451`): Host A `online`; Host B (`rtx4060-worker`) offline >4 days in `standby` backoff mode — no workloads forced onto Host B.
  - Truncation fix: `98a28451` produced a `2,633`-char finding (no file artifact), previously cut off at `[:700]`. Replaced with `prepare_report_summary_and_attachment()` — clean boundary preview + full redacted `report.md` attachment whenever finding exceeds `950` chars.

- **Adaptive Swarm Intelligence** (`engine/adaptive_swarm.py`, `PRODUCT_MASTER_SPEC.md` ADR-S01..S06):
  - All 7 review findings from `ce8b04f` resolved: provider-capped org selection + `waiting_for_providers` on exhaustion, durable `SQLiteAgentLeaseStore` with orphan recovery, real receipt/SHA-256 verification gate, direct `experience_memory_bridge` promotion & recall, canonical `Path.resolve()` + `is_relative_to()` control-plane protection, and `plan_execution()` integrating `opportunistic_host.select_host()`.
  - **Live E2E verified (`evals/swarm_e2e_results.json`):** `plan_execution()` selected `peer_review` (`host_a`, GPU `0%`). Single-agent (`agy`): `19.42s`; Swarm (`codex` `6.72s` + `agy` `7.44s`): `14.16s` (`disagreements_preserved: 2`, `verified: true` via real `unittest` receipt `0.19s`, `memory_promotion: true`, `isolated_other_project_len: 0`, `active_leases_after_retire: 0`).
  - Persistent goal-driven loop (`duo-autodev-tick.timer` 15m, `autonomous_dev_loop.py`): autonomously derived and executed `auto-fix-claude-discovery` (`autodev-f9d003330edf`) from an empty-pending backlog.
  - Consolidated product suite: **35/35 tests passed** in `4.831s` (`test_adaptive_swarm`, `test_autonomous_dev_loop`, `test_discord_companion`, `test_experience_memory_bridge`, `test_opportunistic_host`, `test_model_control`).

## Open Research Issues (`RESEARCH_ISSUES.md`)
- **RI-001 (Dot):** Shared RNG evaluation confound (`s + 999`) across E008–E017 conditions.
- **RI-002 (Dot):** Repeated exposure of `final_test` across E008–E017 (dev-exposed, not a sealed holdout).
- **Decision:** Keep deterministic `heuristic_orchestrator` active; do not promote learned RL policies until real `dispatch17` data volume grows beyond `n=6` and a sealed holdout evaluation passes.

## Next Autonomous Engineering Milestone
1. Wire read-only `experience_memory_bridge.recall_lessons()` into an opt-in planning-context helper for isolated runtime tasks so real completed lessons inform future retries/model selection.
2. Check `origin` for any new Dot handoff notes on next checkpoint.
