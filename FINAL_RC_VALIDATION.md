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

## 3. Idle Performance Baseline Comparison (`n=10` cold / `n=10` warm)
After applying the minimal 2-line CLS reservation fix in `engine/ui19.js` (`.dw-topbar { min-height: 2.4rem }` and `.dw-shell { min-height: 60vh }`):

| Metric | v19.3 Idle Baseline | Before CLS Fix (Idle) | After CLS Fix (Idle) | Status |
| --- | --- | --- | --- | --- |
| Cold TTFB median (ms) | `3.45` | `2.35` | **`2.35`** | PASS |
| Cold FCP median (ms) | `142.0` | `116.0` | **`118.0`** | PASS (`<= 150 ms`) |
| Cold Load median (ms) | `127.8` | `102.05` | **`98.45`** | PASS |
| Cold LCP median (ms) | `208.0` | `170.0` | **`166.0`** | PASS |
| Cold CLS (median / P95 / max) | `0.0` | `0.0229` (`DIV.dw-shell`) | **`0.0` / `0.0` / `0.0`** | PASS |
| Warm TTFB median (ms) | `2.85` | `2.25` | **`2.70`** | PASS |
| Warm FCP median (ms) | `70.0` | `62.0` | **`58.0`** | PASS (`<= 100 ms`) |
| Warm Load median (ms) | `59.75` | `48.55` | **`49.85`** | PASS |
| Warm LCP median (ms) | `120.0` | `76.0` | **`80.0`** | PASS |
| Warm CLS (median / P95 / max) | `0.0` | `0.1489` / `0.2417` | **`0.0` / `0.0` / `0.0`** | PASS |
| Overflow (`1440`/`1280`/`768`/`390`) | `false` | `false` | **`false` (all 4)** | PASS |

## 4. Known Non-Blocking Notes
- Physical dual-host GPU execution remains deferred (`BLOCKED`, external occupancy on Host A).
- Ready for user UX acceptance on `http://127.0.0.1:18767/?runtime19=1` (no production changes applied).
