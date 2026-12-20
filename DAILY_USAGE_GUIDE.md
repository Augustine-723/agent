# DuoAI v19.2 Daily Usage Guide

本指南說明如何在日常操作中使用 DuoAI Workspace（隔離預覽：`http://127.0.0.1:18763/?runtime19=1`；正式版待授權切換後為 `18747`）。

## 1. 三區介面（Minimal Workspace）

主要畫面維持三個核心區域：

- **Projects**：切換專案、展開「建立專案」建立新專案（支援 `AUTONOMOUS`、`SUPERVISED`、`MANUAL` 授權模式）。
- **Conversation**：以自然語言送出任務、選擇執行角色（`investigator`、`builder`、`reviewer`、`synthesizer`），並檢視 Agent 回覆的 `finding` 與 `next_step`。
- **Activity**：檢視任務狀態、執行後端（`codex`／`agy`／`claude`／`tool`）、Session ID、原因、任務控制按鈕、工具收據與證據。

## 2. 日常操作流程

1. **建立專案**：展開 Projects →「建立專案」，填入專案識別碼、名稱、目標與授權模式（預設 `AUTONOMOUS` 避免重複人工核准）。
2. **交付任務**：在 Conversation 輸入需求並送出；同一次送出具有 `request_id` 冪等保護。
3. **控制任務**：
   - `QUEUED`：可「暫停」或「取消」。
   - `PAUSED`：可「恢復」或「取消」。
   - `BLOCKED_APPROVAL`（`SUPERVISED` 專案）：可「核准」或「取消」。
   - `RUNNING`（工具與受限 CLI 任務）：可「取消」。
4. **使用已授權工具**：展開 Activity →「已授權工具」，選擇工具並填寫符合 JSON Schema 的參數後提交。完成後可點擊「工具收據與證據」查看雜湊驗證後的輸出檔案內容。
   - 若專案尚未授權工具，需由本地操作員執行：
     ```bash
     python engine/runtime19.py --dev-state <STATE> grant-tool <<< '{"project_id":"<id>","tool_id":"native.json-summary"}'
     ```
5. **進階與原有功能（漸進揭露）**：展開 Activity →「活動歷史與資源」，可一鍵切換至：
   - **研究、主機與額度**：檢視 Host A / Host B 狀態、GPU 占用與模型額度視窗。
   - **模型討論與檔案**：原有 `talk` 討論紀錄與檔案檢視。
   - **工程工作區、Terminal 與 Git**：原有 `agent8` 工程操作介面。

## 3. 額度與離線節點行為

- 當所有模型額度耗盡時，任務會保持 `QUEUED`（`reason='quota exhausted'`）並保留原 Task ID，不耗損重試次數；確定性工具任務仍可正常執行。
- Host B（`rtx4060-worker`）為按需上線節點，關機屬正常狀態，不影響 Host A 的日常任務與網頁操作。
