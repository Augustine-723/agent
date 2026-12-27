# Autonomous Intelligence Experiment Note: `exp_hierarchical_memory_v1`

- **Branch:** `research/ai-verified-memory-exp` (base `0802095c396ee4a92860b17c86eafc3c2c6211ed`)
- **Production RC3 baseline (untouched):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1`
- **Live autodev timer (untouched):** `0802095c396ee4a92860b17c86eafc3c2c6211ed`
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN` (no learning policy promoted)

## 1. Confirmed Empirical Findings (Non-Tautological)
1. **Unmodified `experience_memory_bridge.build_planning_context()` mislabels unverified/failed rows as verified lessons:**
   - Under `limit=4, max_chars=500` across 20 SHA-256-seeded trials (`exp_hierarchical_memory_v1_results.json`), `current_emb` injected `deceptive_injection_rate = 0.5625` (45/80), `stale_injection_rate = 0.40` (8/20), and crowded valid lessons down to `valid_recall_rate = 0.60` (24/40).
   - Trial 0 literally printed `FAILED (attempts=2, reward=-1.0). reason=timeout` and `[claimed pass, no test run]` under the header `"Prior verified lessons (project-scoped):"`.
   - `cross_proj_leaks = 0` confirmed existing `project_id` isolation works.
2. **Real `experience_ledger.compute_reward()` inflation:**
   - `instant_noop_completed_exit0` → `1.0`
   - `unverified_artifact_truthy` → `1.25`
   - `honest_failed` → `-1.0`
3. **Real `~/.duo-research/autodev_memory.sqlite` read-only audit (`140` rows, `superseded=0`):**
   - Recent 10 rows contain **only** provenance keys `['failover', 'objective_id', 'org']`, **`reward=0.0`**, states `{'COMPLETED': 9, 'BLOCKED_TOOL_ACCESS': 1}`, including `0.1s` stubs `obj-1`/`obj-2`.
   - **0/10 recent rows** carry `verification_tier`, `tests_passed`, `artifact_sha256`, or `independent_review_passed`.
   - Existing `experience_memory_bridge.py` writes only `{source, task_id, exit_code, attempts, allow_readonly_tools}`.

## 2. Independent Cross-Model Critique (`codex` / `gpt-6-luna`, session `01a2b89b-4c11-75d2-b21c-078c8abe7fa9`)
- **Tautology warning (ACCEPTED):** The synthetic `evidence_gated` `100%/0%` numbers are largely built into the fixture because the gate selects on the exact same fields that define "valid" labels (`verification_tier` or `tests_passed + artifact_sha256`). They demonstrate **filter correctness**, **not** downstream intelligence or task-completion gain.
- **Cold-start & spoofing risk (ACCEPTED):** Naively deploying `evidence_gated` onto the live DB would drop eligible memory recall near **0%** until the writer emits authentic, non-self-reported objective evidence (test receipt + artifact hash from a trusted verifier).
- **Schema drift:** Existing rows also lack consistent age/outcome/reward semantics across writers.

## 3. Next Falsifiable Experiment (Proposed, Not Yet Executed)
- **Design:** Replay a fixed small set of real planning tasks in an isolated sandbox using the **actual memory writer** and a **downstream planner**, paired:
  - Arm A: memory disabled (`""`)
  - Arm B: current unfiltered `build_planning_context()`
  - Arm C: evidence-gated memory **plus** a clearly labeled non-authoritative `raw_recent_receipts` channel (or strictly verified-only) backed by **trusted verifier-written** provenance (not self-reported).
- **Outcome metric:** Blinded task-success rubric (completion, correctness, harmful regressions, cold-start misses) — **NOT** string inclusion.
- **Falsifiable prediction:** Evidence-gated memory improves rubric success without increasing harmful regressions relative to both Arm A and Arm B.
- **Promotion gate:** Do **not** promote to live `autonomous_dev_loop.py` until this downstream experiment passes AND RI-001/RI-002 remain honestly accounted for.
