# DuoAI — AI Research Operating System (v16 Additive Upgrade)

本升級採用 **Additive Architecture**：在**不替換、不削弱**原有 DuoAI 多模型研究功能的原則下，於既有 `studio.sqlite`、`scheduler15.py`、`usage.py`、`routing.py`、`accounts.py`、`personal130.py`、`duoctl.py` 與 `Duo.py` 之上新增 Research Orchestrator 控制層 (`engine/orchestrator16.py`)。

- **Zero new frameworks / zero second DB / zero second daemon**：沿用既有 `duo-engine.service`（`127.0.0.1:18747`）與 60 秒 `duo-scheduler.timer`。
- **Default Safe Mode**：`final_CC_2026` 初期註冊為 `mode=read_only`、`owner=antigravity`，並持有 `project:final_cc_2026` 單一所有權鎖，確保 DuoAI 不干擾任何正在執行的 Antigravity 訓練任務。

---

## Phase 0 — Existing Capability Inventory（真實狀態盤點）

| 原有功能 | 實作位置 | 回歸驗證狀態 | 備註 |
|---|---|---|---|
| GPT / Gemini / Claude 多模型討論 | `engine/studio.py`, `engine/Duo.py` | 已保留並通過測試 | `talk` 分頁完整保留；Orchestrator 僅於重大瓶頸呼叫 |
| 研究規劃與品質評分 | `engine/studio.py` (`reviews`, `projectSave`), `engine/research117.py` | 已保留並通過測試 | 5 指標品質評分與 `requirements116`（7 rows）完整保留 |
| 模型額度監控（5 小時 / 每週） | `engine/usage.py` (`usage.snapshot()`) | 已實測通過 | Codex 5h/168h、Gemini 5h/weekly、Claude/GPT 3p 5h/weekly 皆即時可讀 |
| 自動模型切換與冷卻路由 | `engine/routing.py`, `engine/agent9.py` | 已保留並通過測試 | `FiveHourPause` 與冷卻路由完整保留 |
| 手動停用模型（GPT 停用） | `engine/studio.py` (`codexPaused`) | 已保留並通過測試 | `adaptive_route()` 嚴格遵守 `studio.paused()` |
| 背景任務與自動續跑 | `engine/agent9.py`, `engine/duo-engine.service` | 已保留（21 筆既有資料） | 既有 `agent9` 表與續跑機制未變更 |
| 實驗管理與證據驗證 | `engine/research.py`, `engine/research117.py`, `engine/evidence12.py` | 已保留（11 筆 `tasks117` / `hypotheses117`） | 未覆寫任何既有資料表 |
| Arena 歷史績效路由 | `engine/arena14.py` | 程式碼已保留；**實機資料尚為 0 筆** | 需累積 ≥ 5 筆同條件紀錄後才會啟用加權排序 |
| 定期排程器（60s Timer） | `engine/scheduler15.py`, `duo-scheduler.timer` | 已實測運作中 | 新增 `research_watchdog` 排程類型（零 LLM） |
| 既有網站與本機資料 | `engine/Duo.py`, `~/.duo-research/studio.sqlite` | 已保留並通過驗證 | `chat114` (6)、`topics114` (9)、`schedules15` (2→3)、`duo_inbox` (4) |

> 盤點前既存回歸測試：`test_accounts test_scheduler15 test_ui15 test_memory14 test_arena14 test_phase_a_p0 test_autonomy121 test_v14` → **57/57 OK (30.8s)**。

---

## Architecture（Additive AI Research OS）

```mermaid
flowchart TB
    UI["DuoAI Web UI\n5 Modes: Discussion · Research · Engineering · Monitor · Review"]
    API["Duo.py (127.0.0.1:18747)\n/orchestrator16 + 既有所有端點"]
    CLI["duoctl.py orch-*"]
    TIMER["duo-scheduler.timer (每 60s, 零 LLM)"]
    ORCH["orchestrator16.py\nWatchdog · Queue · Locks · Scheduler · Evaluator · Research Loop"]
    EXISTING["既有模組重用\nstudio.py · agent9.py · usage.py · routing.py · accounts.py · arena14.py · personal130.py"]
    DB[("~/.duo-research/studio.sqlite\norch_* 新增表 + 既有所有表")]
    HOSTA["Host A (local)\naugustine · RTX 2060 SUPER"]
    HOSTB["Host B (SSH BatchMode)\nrtx4060-worker · RTX 4060 (WSL)"]

    UI --> API
    CLI --> ORCH
    TIMER --> ORCH
    API --> ORCH
    ORCH --> EXISTING
    ORCH --> DB
    ORCH -->|"Read-only Telemetry"| HOSTA
    ORCH -->|"Read-only Telemetry"| HOSTB
```

### 5 Working Modes（不移除任何既有分頁）

1. **Discussion Mode** (`talk`) — GPT / Gemini / Claude 多模型討論。
2. **Research Mode** (`studio`) — 研究規劃與 `Hypothesis → Design → Execute → Evaluate → Review → Decision` 循環。
3. **Engineering Mode** (`agent8`) — 背景 Agent、程式修改、測試與 CI 接續。
4. **Monitor Mode** (`orchestrator16`) — Attention-Layered 監控中心（主畫面最多 3 項核心 KPI：**目標進度 / 最佳成果**、**雙主機健康度**、**模型額度與路由**，其餘細節採折疊分層）。
5. **Review Mode** (`evidence`) — 品質評分、實驗對照、證據核查與決策歷史。

---

## `final_CC_2026` Read-Only Integration（2026-12-20 實測）

- **Project ID**：`final_cc_2026`（`mode=read_only`, `owner=antigravity`）
- **Single-Owner Lock**：`project:final_cc_2026` 由 `antigravity:agy-research` 持有（拒絕 DuoAI 重複派工或控制）
- **Metric Filter（Apples-to-Apples）**：`{"episodes": 100, "seed_base": 500000}`（僅比較 `dev100` 切分，避免 30-seed `200000+` 與 `dev100` 誤比造成假退化）
- **目前最佳 `dev100` 成果**：`runs_obj/e69b_cf_a20_s42` → **`63.0%` (`63/100`, C=36, T=1, 4ep=56%)**，距離目標 `75.0%` 差距 `12.0 pp`
- **Evaluator 評估結論**：`stagnation`（近 4 筆 `dev100` 實驗無顯著進步；因 `auto_discuss=False` 未額外消耗 LLM Token）
- **Host A (`host-a`, local)**：`online` (`ok`, `128.4ms`) · CPU `8.98 / 6 cores` · RAM `72.4%` · Disk 剩 `300.66 GB` · `RTX 2060 SUPER` (`813/8192 MiB`, `56°C`) · tmux: `agy-research`, `r2d2_e59d_attn`
- **Host B (`host-b`, SSH `rtx4060-worker`)**：`online` (`ok`, `1487.7ms`) · CPU `12.92 / 16 cores` · RAM `86.1%` · Disk 剩 `942.43 GB` · `RTX 4060` (`1383/8188 MiB`, `44°C`, 透過 `/usr/lib/wsl/lib/nvidia-smi`) · tmux: `e69a_r2_collect`, `e69b_cf_sweep`, `r2d2_e59c_t1`, `r2d3_e59_b`
- **Antigravity 訓練任務確認未受干擾**：雙主機所有 tmux session 在整合前後均保持原樣執行。

---

## Verified CLI Agent Interfaces（官方介面、零繞過）

| CLI | 安裝 | 登入狀態 | 版本 | 非互動執行 | JSON Schema | 續跑 | 額度 API | GUI 直控 |
|---|---|---|---|---|---|---|---|---|
| `codex` | 是 | 已登入（ChatGPT） | `0.177.4` | 是 (`exec`) | 是 (`--output-schema`) | 是 (`exec resume`) | 是 (`app-server`) | **否** |
| `agy` | 是 | 已登入（Google OAuth） | `1.6.1` | 是 (`-p` / `stream-json`) | 是 (`--json-schema`) | 是 (`--conversation`) | 是 (`usage --json`) | **否** |
| `claude` | **否** | — | — | 否 | 否 | 否 | 否 | **否** |

> 說明：Claude 模型目前是透過 `agy` 的 `3p` 額度群組提供；未假設可直接控制 Antigravity GUI，且未繞過任何登入、沙箱或權限檢查。

---

## CLI 操作指令 (`engine/duoctl.py`)

```bash
PY=/home/augustine/DuoAI-dev/.venv/bin/python
CTL=/home/augustine/DuoAI-dev/engine/duoctl.py

# 總覽與 Watchdog
$PY $CTL orch-status
$PY $CTL orch-watchdog                    # 單次零 LLM 雙主機巡檢（read-only）
$PY $CTL orch-bootstrap                   # 註冊/重整 final_CC_2026 唯讀監控與 60s 排程
$PY $CTL orch-hosts                       # 雙主機最新遙測

# 佇列、資源鎖與恢復
$PY $CTL orch-queue --project final_cc_2026
$PY $CTL orch-task-add <proj> "<title>" --priority 60 --host host-b --lock gpu:host-b --depends <tid>
$PY $CTL orch-lock <key> <duo|antigravity|human> <owner_id> --note "..."
$PY $CTL orch-unlock <key> --owner-kind <kind> --owner-id <id>
$PY $CTL orch-recover --project <proj> --stale-seconds 1800

# 額度路由、Adapter、工作區隔離與研究循環
$PY $CTL orch-quota
$PY $CTL orch-route --difficulty simple|complex|critical
$PY $CTL orch-adapters --force
$PY $CTL orch-modes
$PY $CTL orch-workspace final_cc_2026
$PY $CTL orch-evaluate final_cc_2026      # 決定性評估（加 --auto-discuss 才會觸發多模型討論）
$PY $CTL orch-hyp-add <proj> "<statement>" --complexity 1
$PY $CTL orch-hyp-advance <hyp_id> <stage> --evidence "..." --decision "..."
$PY $CTL orch-events --project final_cc_2026 --limit 30
```

---

## Validation Summary（Phase 9 真實結果）

| 驗證項目 | 結果 | 證據 |
|---|---|---|
| Existing Feature Regression Test | **PASS (57/57)** | `unittest test_accounts test_scheduler15 test_ui15 test_memory14 test_arena14 test_phase_a_p0 test_autonomy121 test_v14` |
| Orchestrator Unit & Integration Suite | **PASS (9/9)** | `test_orchestrator16.py`（故障分類、有限重試、依賴鎖、恢復、路由、隔離、研究循環、切分防護） |
| Combined v15/v16 Suite + JS Syntax | **PASS (29/29 + `node --check`)** | `test_orchestrator16 test_scheduler15 test_ui15 test_accounts` + `ui114.js` |
| Dual Host Monitoring | **PASS (2/2 online)** | Host A local (`128.4ms`) + Host B SSH (`1487.7ms`)，含 WSL `nvidia-smi` |
| Persistent Queue & Recovery Test | **PASS** | DAG 解鎖、指紋去重、資源鎖阻擋、逾時/故障有限重試後標記 `blocked` |
| Agent Adapter Compatibility Test | **PASS** | `codex 0.177.4`、`agy 1.6.1`、`claude` 未安裝，`gui_direct_control=False` |
| Quota Routing Test | **PASS** | `simple→single`, `complex→primary_review`, `critical→multi_model_discussion`, `all_exhausted→local_only` |
| Cross-Project Isolation Test | **PASS** | `assert_project_isolation` 攔截跨專案任務操作 |
| Live Website & Scheduler Verification | **PASS** | `http://127.0.0.1:18747/` 回傳 `orchestrator16View`；`schedule-run research-watchdog` → `主機健康 2/2` |
| **8–12 Hour Unattended Execution Test** | **待持續觀察（尚未滿 8–12h）** | 60s `duo-scheduler.timer` 已啟用並運作中；無法在單次回合宣稱已完成 8–12 小時實測，需於背景運行滿時數後檢視 `orch-events` 與 `schedule-history --id research-watchdog` 驗收 |

---

## Autonomous Capabilities vs Manual / Platform Boundaries

### 目前可完全自主執行（零 LLM 或受額度保護）
- 每 60 秒監控 Host A / Host B 的連線、SSH、CPU、RAM、Disk、GPU（含 WSL）、`tmux`、訓練程序、Log 心跳與異常分類（有限重試 + 狀態轉移通知）。
- 唯讀自動收集 `val_best.json` / `results.json` / `metrics.json`，依 `metric_filter` 執行同切分（`dev100`）最佳成果更新與退化/停滯判定。
- 持久化研究佇列 DAG 依賴解鎖、優先順序排程、指紋去重、單一所有權資源鎖保護與逾時/故障有限重試恢復（僅限 `mode=managed` 且 `owner=duo` 任務）。
- 依任務難度、額度與手動停用規則進行單模型 / 主+審 / 多模型路由；全部額度耗盡時保存狀態並維持本地監控與排程。
- 研究假設指紋去重、複雜度上限防護（Evidence-Guided Adaptive Complexity）與 `Hypothesis → Design → Execute → Evaluate → Review → Decision` 階段把關。

### 仍需人工授權或受限於平台能力
- **將 `final_CC_2026` 從 `read_only` 切換為 `managed`**：須待你確認移交所有權並釋放 `project:final_cc_2026` 鎖後，DuoAI 才會派發或重啟任務。
- **直接控制 Antigravity GUI 對話視窗**：官方平台不提供 GUI 遙控介面；跨系統協作採官方 `agy` CLI 與唯讀檔案/日誌。
- **開啟自動多模型討論 (`auto_discuss=True`)**：預設關閉以保護 Token；須由你明確啟用或手動執行 `orch-evaluate --auto-discuss`。
- **CLI 登入授權過期**：`codex login` / `agy login` 須由本機使用者親自完成，系統不繞過任何安全驗證。
- **Arena 歷史績效加權**：目前 `arena14` 資料表為 0 筆，需累積 ≥ 5 筆同條件紀錄後才會生效。
- **8–12 小時無人值守驗證**：排程已上線，須待實際經過 8–12 小時後再做最終簽核。
