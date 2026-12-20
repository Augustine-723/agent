# Unified Model Control Audit — DuoAI v19.2

## Status: **`PASS`（隔離分支完成實作與驗收；正式環境 `18747` 未更動）**

- **隔離分支**：`feat/v19.2-model-control`（工作目錄：`~/DuoAI-v19.2-model-ctrl`）
- **隔離預覽 URL**：`http://127.0.0.1:18765/?runtime19=1`（`duo192-model-ctrl-preview.service`）

## 1. 既有 CLI 能力盤點（實測）

| 後端 | 安裝狀態 | 模型參數 | 推理強度參數 | 模型清單探索 |
| --- | --- | --- | --- | --- |
| `codex` | 已安裝 | `-m, --model <MODEL>` | `-c model_reasoning_effort=<effort>` (`low`/`medium`/`high`/`xhigh`) | CLI 無 `models` 子命令；保留 `Auto` 或由使用者明確指定（不偽造清單） |
| `agy` | 已安裝 | `--model <MODEL>` | `--effort <none\|low\|medium\|high\|xhigh\|max>` | 支援 `agy models`（實測回傳 Gemini 4 Neon/Carbon/Helium/Hydrogen 系列與 Orchestrator） |
| `claude`（經 `agy`） | 已安裝 | `--model <MODEL>` | `--effort <low\|medium\|high>` | 支援 `agy models`（實測回傳 Claude Opus/Sonnet 5.5 系列） |

## 2. 確認的缺口與最小化修補（零新架構、零新資料表）

1. **`engine/agent_protocol19.py`**：
   - 新增 `EXECUTION_MODES`（`adaptive`、`single`、`multi-review`）、`EFFORTS`、`SAFE_MODEL`。
   - 新增 `validate_selection()`、`cli_model_args()`，並讓 `candidates()` 在 `single` 模式下嚴格鎖定指定後端、在 `adaptive` 模式下保留 fallback。
2. **`engine/dispatch17.py`**：
   - `_execute_cli()` 改用 `cli_model_args()` 傳遞明確 `model`/`effort`（無覆寫時保留原 `claude-sonnet-5-5-low` 與 `peer181` `gemini-4-hydrogen-low` 預設）。
   - 新增 `extract_verified_model()`：**僅在 CLI JSON 明確回報 `model` 欄位時**記錄 `verified_model`（絕不偽造）。
   - `dispatch` 事件記錄 `requested_agent`/`requested_model`/`requested_effort`/`execution_mode`；`watch` 事件記錄 `verified_model`。
3. **`engine/runtime19.py`**：
   - 新增 `discover_models()`（快取 300s，實測呼叫 `agy models`，不偽造 Codex 清單）。
   - 新增 `configure_models()`，持久化於既有 `orch_projects.config`（`dispatch17.agents` + `runtime19.model_defaults`）。
   - `submit()` 支援專案預設與單次任務覆寫，並於後端強制拒絕已停用的 provider。
   - `workspace()` 新增 `model_control`（含模型清單、`orchestrator16.quota_status()` 額度快照、可用模式與強度）。
4. **`engine/ui19.js`**：
   - 於 Conversation composer 旁直接提供 **後端（Auto/明確指定）**、**模型（Auto/已探索清單）**、**推理強度** 與 **協作模式（`adaptive`/`single`/`multi-review`）** 選單。
   - 新增折疊式 **「模型、額度與專案預設設定」**（Provider 啟停核取方塊、即時額度快照、儲存專案預設）。
   - Activity 任務卡清楚標示請求模型／強度／模式（與執行後端／Session 區隔）。

## 3. 驗收證據

- **單元測試（隔離 `HOME`）**：
  - `test_model_control.py`：**6/6 OK**（1.546s）— 涵蓋專案預設與單次覆寫、停用 provider 阻擋、CLI 參數傳遞、`single` vs `adaptive` fallback、不偽造 `verified_model`、`workspace.model_control`、額度耗盡暫停與 fallback。
  - `test_runtime19.py`：**12/12 OK**（4.189s）
  - `test_tool_runtime191.py`：**5/5 OK**（0.957s）
  - `test_readiness192.py`：**3/3 OK**（0.654s）
- **隔離預覽截圖**：[model_control_preview.png](acceptance/model_control_preview.png)

## 4. 已知限制（非阻斷）
- Codex CLI 未提供內建 `models` 清單子命令，故 UI 不偽造未確認的 Codex 模型 ID。
- 目前 `dispatch17.parse_result()` 僅於 CLI JSON 含 `model` 欄位時回填 `verified_model`；若特定 CLI 版本未輸出該欄位，系統如實保留為 `None`。
- 正式環境 `18747` 尚未套用此分支（需另行授權合併）。
