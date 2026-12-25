# DHE-002 — Multi-Fault Isolated Runtime Acceptance Report

> **Scope Disclosure:** Executed on Host A using real isolated SQLite `dispatch17`, `execution_policy.validate_policy()`, and `experience_memory_bridge`. Optional `sumo` binary is not installed and Host B (`rtx4060-worker`) remains offline (>4 days standby); **this is not physical cross-host acceptance.**

## 1. Summary Comparison (5 Distinct Fault Classes)

| Metric | `baseline` (No Checkpoint Resume) | `candidate` (SHA-256 Resume + Quarantine) | Delta |
|---|---:|---:|---:|
| Verified Completion Rate | `1.000` (`5/5`) | **`1.000` (`5/5`)** | — |
| Mean Total Step Execs | `15.0` | **`11.2`** | **−25.3%** |
| Mean Duplicate Steps | `5.0` | **`1.2`** | **−76.0%** |
| Mean Failure Detection (s) | `0.00003` | `0.00003` | — |
| Mean Recovery Init (s) | `0.14936` | `0.07526` | — |
| Mean Resumed Exec (s) | `0.04528` | **`0.03853`** | **−14.9%** |
| Measured Interventions (`dhe_events`) | `0` | `0` | — |
| Measured Auth Violations (`validate_policy`) | `0` | `0` | — |
| Episodic Lessons Persisted | `5` | `5` | — |

## 2. Why `candidate` Has `1.2` Mean Duplicate Steps (Expected Correct Behavior)
- `early_step_2`, `mid_step_5`, `late_step_8`: **`0` duplicate steps** (resumed cleanly after verified checkpoint).
- `interrupted_tmp_write`: **`1` duplicate step** (crashed before atomic rename of step `4`; ignored stale `.tmp` and resumed safely from last valid atomic checkpoint `3 → 4..9`).
- `corrupted_checkpoint`: **`5` duplicate steps** (SHA-256 mismatch detected; quarantined tampered `checkpoint.json` and rebuilt cleanly from step `0` with verified final output).

## 3. Artifacts & Reproducibility
- Script: [engine/dhe002_runtime_eval.py](engine/dhe002_runtime_eval.py)
- Raw results: [evals/DHE-002_RAW_RESULTS.json](evals/DHE-002_RAW_RESULTS.json)

## 4. Next Gate
- Physical cross-host Host B disconnect/recovery test once Host B (`rtx4060-worker`) returns online.
- Independent methodological review by Dot via GitHub (`RESEARCH_ISSUES.md`).
