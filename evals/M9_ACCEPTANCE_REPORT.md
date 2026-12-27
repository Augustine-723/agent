# M9 Final Scientific Replication & Autonomous Operation Acceptance — Report

- **Candidate Branch / Worktree:** `research/ai-verified-memory-exp` (`/home/augustine/DuoAI-ai-research`)
- **Production RC3 Baseline (UNTOUCHED):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1`
- **Live Autodev Scheduler (UNTOUCHED):** `0802095c396ee4a92860b17c86eafc3c2c6211ed`
- **Independent Codex Verdict:** **`PASS_RESEARCH_ONLY`** (session `01a2b8c4-6e44-7ad3-aebd-669bd7194246`)
- **Methodological Gates:** `RI-001 = OPEN` (legacy `e016`/`e017` `s + 999`; SHA-256 disjointness enforced in M9), `RI-002 = OPEN` (legacy `final_test`; fresh sealed holdout used in M9).

## 1. `m9-exp-01` — Content-Matched Replication (`32` isolated `agy` calls, `canary=0/32`, `35.27s`)
Artifact: `evals/exp_m9_01_content_matched_results.json`.

| Arm | Exact Correct | Accuracy | Neg. Transfer | Mean Items | Mean Prompt Chars | Mean Latency |
|---|---:|---:|---:|---:|---:|---:|
| `no_memory` | 0/8 | 0.0% | 0 | 0.0 | 294.8 | 3.95s |
| `unfiltered_matched` | 8/8 | 100.0% | 0 | 4.0 | 743.8 | 4.26s |
| `verified_matched` | 8/8 | 100.0% | 0 | 2.0 | 876.8 | 4.51s |
| **`verified_contextual_matched`** | **8/8** | **100.0%** | **0** | **1.0** | **604.2** | **4.21s** |

- **Result:** Once factual content (including counterexamples) was matched, M8's `3/3` vs `2/3` accuracy gap disappeared (`8/8` vs `8/8`). `verified_contextual_matched` delivered **context efficiency only**: **`-18.8%` prompt chars** vs `unfiltered_matched` and **`-31.1%`** vs `verified_matched`.

## 2. Hardened Minimal Research Backlog Adapter
- Code: `engine/research_backlog_adapter.py` + `engine/test_research_backlog_adapter.py` (**`3/3 OK`**).
- Protections verified: `fcntl.flock` exclusive lock (6-thread concurrent import: `6` added, `0` dups), `tmp` + `fsync` + `os.replace` atomic write, case-insensitive deduplication, `approved_for_autodev=True` authorization gate, and `validate_completion_claim()` (rejects missing file, SHA-256 mismatch, and non-hex/non-ASCII expected digests).
- **Single-scheduler architecture preserved** (zero second scheduler).

## 3. Isolated 3-Tick Unattended Canary (`autonomous_dev_loop.py --tick`)
- Separate writable `DUO_AUTODEV_STATE_DIR` (cleaned up after run); live DBs untouched.
- Artifact: `evals/exp_m9_02_isolated_canary_results.json`.
  - **Tick 1:** `m9-canary-obj-1-rng-audit` → `COMPLETED` (`20.2s`, exit `0`, receipt verified)
  - **Tick 2:** `m9-canary-obj-2-sha-edge` → `COMPLETED` (`23.52s`, exit `0`, receipt verified)
  - **Tick 3:** Autonomously replanned **`auto-intel-bench-grade-audit`** → `COMPLETED` (`33.43s`, exit `0`, receipt verified, `memory_recalled=true`), then transitioned cleanly to **`dormant` (`no_pending_work`, `3600s`)**.
  - **Total productive execution:** `77.15s`, `3/3 COMPLETED`, `0` overlaps, `0` reserve violations.

## 4. Disclosed Limitations & Conditions Before Any Live Activation
1. **`RI-001` & `RI-002` remain `OPEN`** for legacy `e016`/`e017` and historical `final_test` exposure.
2. **No accuracy superiority** of verified/contextual memory over content-matched unfiltered memory (`8/8` vs `8/8`); only **prompt-size efficiency** (`604.2` vs `743.8` / `876.8` chars) was demonstrated.
3. **Canary repo-selection caveat:** `autonomous_dev_loop.py` ran against its default repo `DuoAI-semantic-core @ 2611237` rather than `DUO_AUTODEV_REPO` env, and sent 1 milestone Discord notice (`message_id=1586813416381882491`, `readback_verified=true`). Fix and revalidate repo-selection before any live adapter activation.

## 5. Rollback Procedure
- Production RC3 (`e31024d`) and live autodev (`0802095c`) were **never modified**.
- Earlier RC3 deployment rollback target remains intact at `/home/augustine/DuoAI-maturity-bench @ d133ec7` with backups at `~/.duo-research/backups/rc3-deploy-20261228-013729/`.
- Earlier autodev rollback backup remains intact at `~/.duo-research/backups/autodev-20261227-172955/`.
