# Direction D — Semantic UI Consolidation Audit

## Status: **READY** (Isolated Branch & Preview — Production Untouched)

- **Baseline**: `release/v19.2-rc @ 9ef1e89`
- **Branch / Worktree**: `fix/direction-d-semantic-ui` (`/home/augustine/DuoAI-semantic-ui`)
- **Isolated Preview**: `http://127.0.0.1:18771/?runtime19=1` (read-only dev copy at `/home/augustine/.duo-semantic-ui-preview`)
- **Production (`18747`)**: **Untouched** (no deploy, no restart, no DB mutation)

---

## 1. Confirmed Defects Fixed in Hosts & Resources (`orchestrator16`)

| Defect | Before (`9ef1e89`) | After (`fix/direction-d-semantic-ui`) |
| --- | --- | --- |
| Residual topic heading | Legacy `<h1 id="heading">研究筆記 4</h1>` rendered above the view | Hidden on non-topic views inside `main[data-runtime19]` |
| Redundant back button | `.zen-back-btn15` (`← 返回對話`) rendered inside `.dw-shell` | Hidden when `main[data-runtime19]` is active (preserved in standalone mode) |
| Legacy heading | `AI Research OS · 研究監控` | Replaced with `主機與資源` |
| Duplicate mode nav strip | `.orch16-modes` (`Discussion / Research / Engineering / Monitor / Review`) duplicated `.dw-rail` | Hidden inside `main[data-runtime19]` (preserved in standalone mode) |
| Unrelated research KPI | `final_CC_2026 · 67.0% / 75% stagnation` shown on Hosts view | Removed (canonical home: `研究任務` / `審查與證據`) |
| Duplicate quota KPI | `模型額度與路由 O 67% · G 51%` duplicated `額度與用量` and right inspector Quota Snapshot | Removed from Hosts view (`include_quota: false` on load) |
| Card soup & table clipping | Nested 4-sided bordered rounded cards & 9-column table overflow | Replaced with Direction D hairline 3-col strip + compact 5-col `tabular-nums` table (zero clip at `1440px`) |
| Connectivity vs Health | Conflated `online` and `degraded · log_stalled` in a single badge | Separated `連線：在線/離線` from `健康：正常/異常` in API and UI |

### Before / After Screenshots
- Before: `prod_direction_d_screenshots/prod_orchestrator16_light_1440.png`, `prod_direction_d_screenshots/prod_orchestrator16_dark_1440.png`
- After:
  - `semantic_ui_screenshots/after_orchestrator16_light_1440.png`
  - `semantic_ui_screenshots/after_orchestrator16_dark_1440.png`
  - `semantic_ui_screenshots/after_orchestrator16_light_390.png`
  - `semantic_ui_screenshots/after_studio_light_1440.png`
  - `semantic_ui_screenshots/after_usage_light_1440.png`
  - `semantic_ui_screenshots/after_conversation_light_1440.png`

---

## 2. Watchdog Stale-Log Investigation (Evidence-Backed Fix)

**Symptom observed in baseline screenshot**: `Host A` showed `degraded · log_stalled` (`連續失敗重試: 1`) referencing `e64_model3.log (10.9h 前)` while no training job was running (`tmux: agy-research`).

**Reproducible evidence from production `orch_events` (read-only query)**:
- `2026-12-21 02:52:28 host-a watchdog_fault log_stalled` — `最新訓練日誌已 39926 秒未更新（門檻 1800 秒）（第 1/3 次）`
- `2026-12-21 02:53:33 host-a watchdog_recovered ok`
- `2026-12-21 02:47:03 host-a watchdog_fault log_stalled` — `39602 秒`
- `2026-12-21 02:38:23 host-a watchdog_fault log_stalled` — `39081 秒`
- `2026-12-21 02:12:28 host-b watchdog_fault log_stalled` — `38098 秒`

**Root cause in `engine/orchestrator16.py`**:
1. `classify_host_fault()` only filtered `Duo.py` and `agy --hub` from `python_procs`, so transient utility/CLI commands (`duoctl.py`, `unittest`, `python3 -c`, etc.) counted as "active training processes".
2. It did not check whether the newest `.status` file already marked the latest run `DONE` (`e63_holdout_a.status = DONE` on Host A, `e72_s123_cont.status = DONE` on Host B).

**Minimal surgical fix**:
- Added `_is_training_process()`, `_latest_log_completed()`, and `_host_connectivity()` in `engine/orchestrator16.py`.
- Exposed `connectivity` and `health` distinctly in `dashboard()`.
- Added regression tests in `engine/test_orchestrator16.py` covering completed `DONE` logs, utility-only processes, and connectivity vs health separation.

---

## 3. Nine-View Semantic UI Audit & Navigation Ownership Matrix

| View ID | Label (`.dw-rail`) | Canonical Responsibility | Defects Found | Resolution |
| --- | --- | --- | --- | --- |
| `conversation` | 對話 | Primary project-scoped agent conversation, task submit, model override | None in shell | Kept clean (720px measure + docked composer) |
| `talk` | 討論與檔案 | Multi-model discussion threads, topic history, file attachments | Redundant standalone drawer chrome already suppressed by `.dw-shell` | Kept `#heading` visible as meaningful topic title |
| `agent8` | Terminal 與 Git | Background engineering agent, workspace files, Git/Docker runs | Residual `#heading` (`研究筆記 4`) & `.chips` above view | Hidden via `main[data-runtime19][data-dw-view="agent8"]` |
| `studio` | 研究任務 | Multi-model research jobs, experiment versions, quality scoring | Residual `#heading` (`研究筆記 4`), `.chips`, redundant `← 返回對話` | Hidden inside `main[data-runtime19]`; verified in screenshot |
| `evidence` | 審查與證據 | Latest synthesis claims, proof logs, verification actions | None blocking | Kept `#heading` visible as topic context |
| `library` | 記憶與資料 | Cross-topic saved excerpts & BM25 search | Residual `#heading` (`研究筆記 4`) & `.chips` above view | Hidden via `main[data-runtime19][data-dw-view="library"]` |
| `experiment` | 配對實驗 | Paired CSV/Python experiments, metrics, history | Residual `#heading` (`研究筆記 4`) & `.chips` above view | Hidden via `main[data-runtime19][data-dw-view="experiment"]` |
| `orchestrator16` | 主機與資源 | Host connectivity, Watchdog health, CPU/RAM/GPU/VRAM/temp/storage, locks, task scheduling, exceptions | Residual heading, back button, `.orch16-modes`, unrelated research KPI, duplicate quota KPI, card soup, table clip, false-positive `log_stalled` | Fully consolidated to Direction D |
| `usage` | 額度與用量 | Official 5h/weekly quota windows, CLI source status, local usage history | Residual `#heading` (`研究筆記 4`), `.chips`, redundant `← 返回對話` | Hidden inside `main[data-runtime19]` |

### Canonical Navigation Ownership Matrix

| Function | Canonical UI Owner | Allowed Contextual Shortcut |
| --- | --- | --- |
| Primary view switching | Left `.dw-rail` + `⌘K` Command Palette | — (removed duplicate `.orch16-modes` & `.zen-back-btn15` inside `.dw-shell`) |
| Theme / Reload / Activity toggle | `.dw-topbar` | — |
| Project switching & creation | Left `.dw-rail` (`專案`) | Empty-state CTA in `conversation` |
| Research goal & best progress | `studio` (`研究任務`) / `evidence` (`審查與證據`) | — |
| Full quota windows (5h / weekly) | `usage` (`額度與用量`) | Compact read-only `Quota Snapshot` in right `.dw-activity` |
| Host connectivity & Watchdog health | `orchestrator16` (`主機與資源`) | — |
| Resource locks, queue, authorized controls | `orchestrator16` (`主機與資源`) | Active task quick controls in right `.dw-activity` |

---

## 4. Validation Summary

- **JS Syntax**: `node --check engine/ui114.js && node --check engine/ui19.js` → **PASS**
- **Unit & Integration Tests**: `test_orchestrator16`, `test_scheduler15`, `test_ui15` → **23/23 OK (17.3s)**
- **Playwright Browser Audit** (`1440×900` Light & Dark + `390×844` Mobile, all 9 views):
  - `console_errors`: `[]`
  - `page_errors`: `[]`
  - `duplicate_ids`: `{}`
  - `overflow_1440`: `{}`
  - `overflow_390`: `{}`
  - `residual_defects`: `{}` (no back button, no legacy heading, no `.orch16-modes`, no table horizontal clip at `1440px`)
  - `cmdk_ok`: `true`
  - `orch_requests_on_load` / `orch_requests_after_wait` (1.5s): `1` / `1` (zero duplicate polling)

## 5. Next Step (Awaiting User Approval)
- Production (`18747`) has **not** been modified or restarted.
- Please review the isolated preview at `http://127.0.0.1:18771/?runtime19=1#view=orchestrator16` and confirm if you approve merging `fix/direction-d-semantic-ui` into `release/v19.2-rc` and restarting `duo-engine.service`.
