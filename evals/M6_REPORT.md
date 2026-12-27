# M6 Experiment 01 Report — Selective Memory Retrieval & Counterfactual Verification

- **Branch:** `research/ai-verified-memory-exp` (base `0ad98bb`)
- **Production RC3 baseline (untouched):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1`
- **Live autodev scheduler (untouched):** `0802095c396ee4a92860b17c86eafc3c2c6211ed`
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN`
- **Promotion Verdict:** **Research evidence only — do NOT promote** until `M6-exp-02` adds the `probe_only` control and probe-failure conditions.

## 1. Data-Leakage Catch (v1 → v2 Provenance Preserved)
- **v1 (`exp_m6_adaptive_memory_results.json`, leaked):** Running `agy --mode plan` with `cwd=/home/augustine/DuoAI-ai-research` allowed `no_memory` to read `exp_m6_adaptive_memory.py` from disk (`no_memory` accuracy erroneously hit **`75.0%`**). Preserved intact as a methodological lesson.
- **v2 (`exp_m6_adaptive_memory_v2_noleak_results.json`, clean):** Re-ran all 40 real `agy --mode plan` calls in **fresh empty `TemporaryDirectory` working directories** (`no_memory` accuracy dropped from `75.0%` → **`25.0%`**, `0%` on `necessary`, `outdated`, and `misleading`!).

## 2. Clean Zero-Leakage V2 Results (`n=8` non-guessable paired tasks × `5` arms = `40` real `agy` calls)
| Condition | Accuracy (n=8) | Holdout Acc (n=4) | Neg. Transfer | Unnec. Retrieval | Probes | Mean Latency | `necessary` | `irrelevant` | `outdated` | `misleading` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `no_memory` | 25.0% | 25.0% | 0 | 0 | 0 | 31.70s | 0% | 100% | 0% | 0% |
| `existing_unfiltered` | 50.0% | 50.0% | 2 | 2 | 0 | 10.12s | 100% | 100% | 0% | 0% |
| `evidence_gated` | 50.0% | 50.0% | **3** | 2 | 0 | 9.82s | 100% | 100% | 0% | 0% |
| `adaptive_retrieval` | 50.0% | 50.0% | 2 | **0** | 0 | 18.04s | 100% | 100% | 0% | 0% |
| `adaptive_with_verify` | **100.0%** | **100.0%** | **0** | **0** | 6 | **6.05s** | **100%** | **100%** | **100%** | **100%** |

## 3. Independent Codex (`gpt-6-luna`) Review (session `01a2b8ab-eaca-7492-bf05-de7a8ebfc3df`)
- **Defensible claim:** In this `n=8` setup, `adaptive_with_verify` scored `8/8` while all non-probing arms scored `4/8` or lower, and `adaptive_retrieval` eliminated unnecessary retrieval (`2 → 0`).
- **Overclaim prevented (missing control):** Without a **`probe_only`** arm (no memory + live probe), we **cannot** yet conclude whether memory added any value over probing current state alone.
- **Why `evidence_gated` had `negative_transfer=3`:** Labeling an item `"Known warning (unverified prior run)"` still exposed poisoned value `'45'` on `holdout-mis-timeout`, and the planner emitted it anyway. Presentation labels alone do **not** neutralize stale/poisoned content.
- **Next concrete experiment (`M6-exp-02`):** Compare `probe_only`, `adaptive_with_verify`, and `memory_only` with **realistic probe cost and probe-failure (timeout/unavailable) regimes** on a freshly randomized non-guessable task set.
