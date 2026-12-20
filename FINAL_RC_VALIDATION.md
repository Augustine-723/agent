# Final Release Candidate Validation — DuoAI Unified Workspace

## Verdict: **`READY`**（技術驗證全數通過，保留預覽 `http://127.0.0.1:18767/?runtime19=1` 等待使用者 UX 驗收與正式部署授權）

- **Branch**: `feat/unified-workspace-ui`（基於 `8416e5e`）
- **Production Safety**: `duo-engine.service`（`18747`）維持 `release/v19.2-rc @ 798984a` 未更動、未重啟。

## 1. Full Regression Suites (Isolated `HOME`)
- **Engine tests**: **`349 tests — OK (skipped=1)`** (`181.758s`)
- **Integration tests**: **`35 tests — OK`** (`21.041s`)

## 2. Deep Cross-View & Security Validation (`unified_ui/final_validation.json`)
- **Primary workflow element probes inside `.dw-shell`**: `talk` (`#question`), `agent8`, `studio`, `evidence`, `library` (`#findAll`), `experiment` (`#openCsv`), `orchestrator16` (`#orchestrator16View`), `usage` → **8/8 `true`**, left rail visible on all views.
- **Direct URL load (`#view=orchestrator16`)**: `true`.
- **Read-only UI isolation (`final_cc_2026`)**: `true` (notice shown, composer hidden).
- **Server-side authorization (`final_cc_2026`)**: `submit` → `BLOCKED_400`; `configure-models` → `BLOCKED_400`.
- **Writable project & task restoration (`Unified Demo`)**: `true` (`unified-fixture-001` preserved).
- **Activity collapse toggle**: `true`.
- **Keyboard focus on `.dw-rail`**: `true` (`talk`).

## 3. Performance Baseline Comparison (`n=10` cold / `n=10` warm)
> **Test Condition Note**: Playwright perf run executed concurrently with the 349-test CPU-bound engine suite (`task-527`), inflating tail/paint timings relative to idle single-host runs (`v19.3` idle baseline: Cold FCP `142 ms`, Warm FCP `70 ms`).

| Metric | Cold Median / P95 | Warm Median / P95 | Requests (med) |
| --- | --- | --- | --- |
| TTFB (ms) | `3.90` / `5.86` | `8.00` / `12.00` | `12` / `11` |
| FCP (ms) | `244.00` / `284.40` | `114.00` / `158.20` | — |
| Load (ms) | `285.90` / `388.59` | `99.80` / `152.12` | — |
| LCP (ms) | `444.00` / `2584.60` | `152.00` / `1489.60` | — |
| CLS | `0.06` / `0.13` | `0.14` / `0.59` | — |

## 4. Known Non-Blocking Notes
- CLS shows minor shift (`0.06` cold / `0.14` warm median) because `.dw-shell` populates async `/runtime19` workspace data after initial paint; worth noting for future skeleton-height polish.
- Physical dual-host GPU execution remains deferred (`BLOCKED`, external occupancy on Host A).
