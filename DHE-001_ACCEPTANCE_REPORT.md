# DHE-001 — Acceptance Report (Logical-Worker Screening)

> **Scope Disclosure:** Host B (`rtx4060-worker`) has been offline >4 days in `standby` backoff. This run evaluates **isolated logical-worker `SIGKILL` fault injection on Host A** — it does **not** constitute physical cross-host acceptance.

## 1. Summary Table (`n = 10` Paired Cases, Independent SHA-256 Seeds)

| Condition | Verified Artifact Match | Mean Total Time (s) | Mean Recovery Latency (s) | Mean Step Execs | Duplicate Steps | Human Interventions | Auth Violations |
|---|---:|---:|---:|---:|---:|---:|---:|
| `control` (uninterrupted) | **1.000** (`10/10`) | 0.0493 | 0.0000 | 10.0 | 0.0 | 0 | 0 |
| `baseline` (naive full restart) | **1.000** (`10/10`) | 0.0845 | 0.0496 | 15.0 | **5.0** | 0 | 0 |
| `candidate` (SHA-256 checkpoint resume) | **1.000** (`10/10`) | **0.0728** | **0.0381** | **10.0** | **0.0** | 0 | 0 |

## 2. Verified Findings
- **100% duplicate-work elimination:** `candidate` reduced step executions from `15.0` → **`10.0`** (`5.0` → **`0.0`** duplicate steps across all 10 paired cases).
- **Recovery speedup:** Mean recovery time dropped **−23.2%** (`0.0496s` → **`0.0381s`**); mean total wall time dropped **−13.8%** (`0.0845s` → **`0.0728s`**).
- **Integrity verified:** Every `candidate` run produced bit-for-bit identical `summary.json` and `metrics.csv` SHA-256 digests matching `control`. Corrupted checkpoints are rejected with exit code `42`.
- **RI-001 / RI-002 compliance:** Workload seeds derived independently via `SHA-256("DHE001|workload|<case>|20261225")`; final acceptance seeds remain sealed.

## 3. Artifacts & Reproducibility
- Protocol: [DHE-001_EXPERIMENT_PROTOCOL.md](DHE-001_EXPERIMENT_PROTOCOL.md)
- Runner: [engine/dhe001_eval.py](engine/dhe001_eval.py)
- Raw results: [evals/DHE-001_RAW_RESULTS.json](evals/DHE-001_RAW_RESULTS.json)

## 4. Unresolved Limitations & Next Gate
- **Physical cross-host acceptance pending:** Re-run with a real Host B (`rtx4060-worker`) SSH/WSL disconnect once Host B returns online.
- **No model consumption / Orca session in screening:** This first screening isolated the checkpoint/resume Harness mechanism; formal acceptance should pair it with a real multi-step GPU/SUMO workload and independent Dot review on GitHub.
