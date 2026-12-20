# Workspace Usability Audit — DuoAI v19.2

## Final Verdict: **`PASS`**（已於隔離分支完成修復與瀏覽器驗收；正式環境 `18747` 未更動）

- **隔離分支**：`fix/v19.2-workspace-usability`（工作目錄：`~/DuoAI-v19.2-ui-fix`）
- **隔離預覽 URL**：`http://127.0.0.1:18764/?runtime19=1`（`duo192-ui-fix-preview.service`）

## 1. 根本原因（Root Cause）

對正式環境 `http://127.0.0.1:18747/runtime19` 執行唯讀檢查後確認：
- 正式環境目前唯一專案為 `final_cc_2026`，其設定為 `mode='read_only'`、`owner='antigravity'`、`skills=[]`。
- `engine/ui19.js` 原本僅在 `data.project?.skills.includes('structured-analysis')` 時渲染輸入框，當 `skills=[]` 且 `tasks=[]` 時直接留白，沒有顯示唯讀原因、擁有權或建立可寫專案的引導。
- 此外，原有 `模型討論與檔案`、`工程工作區、Terminal 與 Git`、`研究、主機與額度` 三個入口被隱藏在 Activity 區底部的折疊 `<details>` 中。

## 2. 最小化修復內容（僅修改 `engine/ui19.js`）

- **Left（Projects）**：新增精簡狀態徽章（`mode`、`owner`、`authorization`），並將三個既有入口（`模型討論與檔案`、`工程工作區、Terminal 與 Git`、`研究、主機與額度`）移至 Projects 下方，移除 Activity 重複連結。
- **Center（Conversation）**：當專案為 `read_only` 或未授權 `structured-analysis` 時，顯示明確原因、擁有者與「建立可寫專案」按鈕（若已有可寫專案亦顯示一鍵切換按鈕），維持唯讀限制不變。
- **Right（Activity）**：`tasks.length === 0` 時顯示簡潔空狀態；修正任務狀態與 Session ID 併排顯示問題（`.runtime19-area article small { display: block }`）。
- **零新架構**：完全重用既有 `/runtime19` API、表單、`request_id` 冪等機制、任務控制與工具收據。

## 3. 驗收證據

### Before / After 截圖
- Before（正式 `18747` 唯讀截圖）：[before_readonly.png](acceptance/before_readonly.png)
- After（隔離 `18764` 唯讀專案）：[after_readonly.png](acceptance/after_readonly.png)
- After（隔離 `18764` 可寫專案與重整恢復）：[after_writable.png](acceptance/after_writable.png)

### 後端授權驗證（Server-Side）
- `runtime19.submit("final_cc_2026", ...)` → `ValueError: dispatch requires a Duo-managed project`
- `runtime19.grant_tool("final_cc_2026", "native.json-summary")` → `ValueError: dispatch requires a Duo-managed project`
- `runtime19.submit_tool("final_cc_2026", "native.json-summary", ...)` → `ValueError: dispatch requires a Duo-managed project`

### 可寫專案端到端驗證（零 LLM 確定性 fixture）
- 建立可寫專案 `ui-demo`（`AUTONOMOUS`、`managed`、`owner: duo`），提交任務 `80b902b1fc464a1a8b68e95417659b88` 並以 fixture executor 完成（Session `ui-fixture-session-001`）。
- 瀏覽器重新載入 `http://127.0.0.1:18764/?runtime19=1` 後，Conversation 完整顯示輸入框、角色選單、原始指令與結果；Activity 正確顯示 `COMPLETED · codex` 與換行後的 Session ID。

### 單元回歸測試（隔離 `HOME`）
- `test_runtime19.py`：**12/12 OK**（3.217s）
- `test_tool_runtime191.py`：**5/5 OK**（0.931s）
- `test_readiness192.py`：**3/3 OK**（0.652s）

## 4. 剩餘可用性差距（非阻斷）
- 正式 `18747` 尚未套用此 `ui19.js` 修補（需使用者另行授權合併至 `release/v19.2-rc` 並重啟 `duo-engine.service`）。
- 互動式 Terminal 與完整檔案管理仍透過 `工程工作區、Terminal 與 Git` 切換至既有分頁。
- 即時模型額度數值未直接嵌入右側 Activity 標題列，透過左側 `研究、主機與額度` 檢視。
