# M6 Complete Research Report (`m6-exp-01` through `m6-exp-04`)

- **Branch:** `research/ai-verified-memory-exp` (base `80262c6`)
- **Production RC3 baseline (untouched):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1`
- **Live autodev scheduler (untouched):** `0802095c396ee4a92860b17c86eafc3c2c6211ed`
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN`
- **Promotion Verdict:** **No learning policy promoted to production.**

## 1. `m6-exp-02` — Causal Ablation (`probe_only` vs. `memory_only` vs. `memory_then_probe` vs. `adaptive_policy`)
- Artifact: `evals/exp_m6_02_probe_ablation_results.json` (`10` fresh paired tasks [`4 dev`, `6 holdout`] × `4` arms = `40` isolated `agy --mode plan` calls, empty `TemporaryDirectory` cwd + `PWD` reset + host-only leakage canary: **`0/40` hits**).
- Note on parser bug preserved: original regex clipped `basalt-ctl-84.sock` → `basalt-ctl-84`. Both raw and corrected counts are reported below:

| Arm | Raw Correct | Corrected Correct | Holdout (Corr.) | Harmful Reg. | Abstentions | Mean LLM / Eff. Latency | `healthy_stale_mem` | `unavailable_valid_mem` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `memory_only` | 7/10 | 8/10 | 5/6 | **1** (`ci-jobs-v1`) | 4 | 4.79s / 4.79s | **0/2** | **3/3** |
| `probe_only` | 7/10 | 7/10 | 4/6 | 0 | 6 | 4.09s / 6.04s | **2/2** | **0/3** |
| `memory_then_probe` | 9/10 | **10/10** | **6/6** | **0** | 3 | 4.29s / 6.24s | **2/2** | **3/3** |
| `adaptive_policy` | 9/10 | **10/10** | **6/6** | **0** | 3 | 4.42s / 6.37s | **2/2** | **3/3** |

- **Causal takeaway:** Memory and live probing play **complementary** roles — `probe_only` eliminates stale-memory harm (`2/2` vs `0/2`) but fails when probes time out (`0/3`), while `memory_only` covers probe outages (`3/3`) but falls for stale memory (`0/2`, `harm=1`).
- **No-advantage negative finding:** `adaptive_policy` tied simple `memory_then_probe` (`10/10` vs `10/10`, `6.37s` vs `6.24s`), so its extra quarantine/conflict wording showed **no incremental benefit** here.

## 2. `m6-exp-03` — Single-Agent vs. Cross-Model Independent Review
- Artifact: `evals/exp_m6_03_cross_model_results.json` (`3` clean controls + `3` real DuoAI-class defects).
- `single_agent` (`agy`): **`5/6`**, `false_positives=1` (`clean-sha256-check`), mean `6.09s`, `6` API calls.
- `cross_model_review` (`agy + codex`): **`5/6`**, `false_positives=1` (`clean-project-isolation`), mean `10.48s` (`+72%`), `12` API calls (`2x` quota), `fixed_single=1`, `broke_single=1`, `agree=4/6`.
- **Negative result preserved:** Both arms caught `3/3` defects; cross-model review traded one false positive for another at **2× API cost and +72% latency**.

## 3. `m6-exp-04` — Read-Only Re-Verification of 31 Legacy Receipts
- Artifact: `evals/exp_m6_04_legacy_31_results.json` (`~/.duo-research/autodev_memory.sqlite`, 140 rows untouched).
- `reproducible_test_receipt` (regex matched `Ran N tests...OK` / `passed`): **`22/31`** *(prose match only — NOT independently re-executed!)*
- `prose_only_unverified`: **`9/31`**
- `masked_blocked_marked_completed`: **`0/31`**

## 4. Independent Codex (`gpt-6-luna`) Review (session `01a2b8b0-885b-7592-8000-fd3ce1a1b0e5`)
- Confirmed combined `memory_then_probe` (`10/10`) outperformed both `memory_only` (`8/10`) and `probe_only` (`7/10`) on this `n=10` task set, while `adaptive_policy` showed no added benefit over `memory_then_probe`.
- Preserved `m6-exp-03` negative result (5/6 vs 5/6 at 2× cost).
- Noted `m6-exp-04` regex only proves narrow pattern presence in receipt prose, not independent re-execution.

## 5. Next Milestone — M7 Autonomous Problem Discovery
- Preregistered, paired evaluation of autonomous problem discovery on fresh code/repos, measuring **independently verified actionable defects found**, **false alarms on clean cases**, **severity**, and **time/call cost**. Keep `RI-001` and `RI-002` **OPEN**.
