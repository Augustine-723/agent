# M8 Continuous Learning, Verified Knowledge Transfer & Isolated Backlog Adapter — Report

- **Branch:** `research/ai-verified-memory-exp` (base `12b8482`)
- **Production RC3 baseline (untouched):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1`
- **Live autodev scheduler (untouched):** `0802095c396ee4a92860b17c86eafc3c2c6211ed`
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN`
- **Promotion Verdict:** **Research evidence only — do NOT promote** to live scheduler or production until content-matched replication passes and owner approves.

## 1. `m8-exp-01` — 3 Sequential Learning Cycles + Sealed Holdout (`32` isolated `agy` calls, `canary=0/32`)
- Artifact: `evals/exp_m8_01_learning_results.json` (`34.71s` wall-clock).

| Arm | Validation (`n=5`) | Sealed Holdout (`n=3`) | Neg. Transfer | Retention (`c1→c2→c3`) | Mean Items | Mean Prompt Chars | Mean Latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| `frozen_no_learning` | 0/5 | 0/3 | 0 | `0→0→0` | 0.00 | 338.4 | 3.81s |
| `unfiltered_learning` | 5/5 | 2/3 | 0 | `1→1→1` | 4.38 | 733.5 | 4.32s |
| `verified_learning` | 5/5 | 3/3 | 0 | `1→1→1` | 2.50 | 1185.6 | 4.37s |
| **`verified_contextual`** | **5/5** | **3/3** | **0** | **`1→1→1`** | **1.00** | **680.9** (`-42.6%`) | **4.30s** |

- **Honest confound recorded (confirmed by Codex review):** The `3/3` vs `2/3` holdout difference (`holdout-counterexample-kv-archive`) is partly an **information-content confound**: the 5-field verified lesson schema explicitly included `counterexample='legacy kv-archive still uses ka1:'`, which the unfiltered raw text lacked.
- **Supported efficiency finding:** `verified_contextual` achieved the same `5/5` validation & `3/3` holdout as `verified_learning` while injecting **60% fewer items (`1.00` vs `2.50`)** and **42.6% fewer prompt chars (`680.9` vs `1185.6`)**.

## 2. Smallest Isolated Research-Backlog Adapter
- Code: `engine/research_backlog_adapter.py` + `engine/test_research_backlog_adapter.py` (`1/1 OK`).
- Translates approved items (`approved_for_autodev=True`) from `evals/M6_BACKLOG.json` (`items`) into `autodev_backlog.json` schema (`objectives`) with strict deduplication, `max_new` cap, atomic write, and `dry_run`. **No second scheduler introduced.** Live `~/.duo-research/autodev_backlog.json` untouched.

## 3. `m8-exp-02` — Unattended Bounded Research Cycle Demo (Isolated Temp Sandbox)
- Artifact: `evals/exp_m8_02_unattended_cycle_results.json`.
- End-to-end loop without manual prompting or live DB mutation:
  1. Adapted approved items via `research_backlog_adapter`.
  2. Selected highest-priority pending objective (`demo-m7-sha256-nonascii-edge`).
  3. Executed deterministic test against the **M7 `clean-sha256-manifest` ambiguity** (`"é" * 64`).
  4. **`hmac.compare_digest` raised `TypeError` → `CONFIRMED_REAL_DEFECT`** (M7 models caught a real edge-case bug in our own benchmark control!).
  5. Recorded SHA-256 receipt, stored 5-field `candidate_only_not_promoted` lesson, and automatically selected next objective (`demo-next-objective`).

## 4. Independent Codex (`gpt-6-luna`) Review (session `01a2b8bd-4a35-70e2-bd62-e888268f87a7`)
- Confirmed the `counterexample` information-content confound in `3/3` vs `2/3`.
- Noted that broader adapter tests, fixing the Unicode `compare_digest` ambiguity, and content-matched replication are needed before RI-001/RI-002 closure or policy promotion.
