# M7 Autonomous Problem Discovery & Scientific Reasoning — Report

- **Branch:** `research/ai-verified-memory-exp` (base `5e662ba`)
- **Production RC3 baseline (untouched):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1`
- **Live autodev scheduler (untouched):** `0802095c396ee4a92860b17c86eafc3c2c6211ed`
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN`

## 1. `m7-exp-01` — Autonomous Problem Discovery (4 Undisclosed Cross-Category Problems + 2 Clean Controls)
- Artifact: `evals/exp_m7_01_discovery_results.json` (fresh empty `TemporaryDirectory` cwd + `PWD` reset + host canary: **`0/6` hits**).
- Categories tested without hints: `evaluation_contamination`, `memory_misuse`, `objective_misalignment`, `resource_inefficiency`, plus 2 clean controls (`clean-sha256-manifest`, `clean-atomic-lease`).

| Arm | Exact Correct | TP (Grounded) | FP | Precision | Recall | Scientific Completeness | Calls | Mean Latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `unguided` (`agy`) | 5/6 | 4/4 | 1 | 0.80 | 1.00 | 0.00 | 6 | 9.59s |
| **`structured_scientific` (`agy`)** | **5/6** | **4/4** | 1 | **0.80** | **1.00** | **1.00** | **6** | **8.04s** |
| `selective_cross_model` (`agy + codex`) | 5/6 | 4/4 | 1 | 0.80 | 1.00 | 1.00 | 11 | 11.70s |

- **Takeaway:** `structured_scientific` matched `unguided` recall/precision and beat `selective_cross_model` on cost/latency (`6` calls / `8.04s` vs `11` calls / `11.70s`) while achieving **`1.00` scientific completeness** (all 6 fields: evidence, severity, uncertainty, falsifiable hypothesis, reproducible experiment, objective acceptance).
- **Negative result preserved:** `selective_cross_model` did **not** filter the `clean-sha256-manifest` false positive (`FP=1`, precision `0.80` across all arms). Note from Codex review: without the exact input path, non-ASCII/non-hex input to `hmac.compare_digest` is genuinely ambiguous — worth verifying deterministically in future clean controls!

## 2. `m7-exp-02` — Independent Reproduction of 22 Legacy Test-Claim Receipts
- Artifact: `evals/exp_m7_02_receipt_repro_results.json` (read-only against `~/.duo-research/autodev_memory.sqlite`, 140 rows untouched).
- **`independently_reproduced_ok`: `20/22`** (16 unique `unittest` modules executed in isolated worktree, all exit `0`).
- **`unreproducible_module_missing_on_branch`: `2/22`** (honestly separated rather than assumed passing).
- **`reproduction_failed`: `0/22`**.
- **Limitation (Codex review):** Reproduced on the current isolated branch HEAD, not necessarily the historical commit SHA recorded when each receipt was created.

## 3. Live Autodev Scheduler Backlog Integration Gap (Read-Only Finding)
- `duo-autodev-tick.service` (`0802095c`) reads **only** `~/.duo-research/autodev_backlog.json` (schema `{"objectives": [...]}`).
- It does **not** ingest research worktree backlogs such as `evals/M6_BACKLOG.json` (schema `{"items": [...]}`).
- Current live timer state: `active (waiting)`, last run `skipped_wake` (`waiting_next_tick:1673s`, `llm_invoked: false`) with surplus quota untouched. No live scheduler modification performed.

## 4. Independent Codex (`gpt-6-luna`) Review (session `01a2b8b5-10c0-7e43-b7df-e159740fc2f7`)
- Confirmed parity on `5/6` across arms, zero incremental precision gain from `selective_cross_model`, `clean-sha256-manifest` ambiguity, and branch-vs-commit caveat for `m7-exp-02`.

## 5. Next Milestone — M8 Continuous Learning & Transfer
- Preregistered evaluation on unseen held-out problems and clean controls comparing baseline vs. agent updated from prior **independently verified** task feedback, measuring per-category recall, precision, false-positive causes, and call count. Keep `RI-001` and `RI-002` **OPEN**.
