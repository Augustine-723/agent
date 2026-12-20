# Production Migration Dry Run Report — v14.0 → v19.2

## 1. 執行摘要

- **執行狀態**：**PASS（已完成真實正式資料庫唯讀線上備份、隔離遷移演練、安全補充驗證與回退演練）**
- **收據檔案**：[duo192_prod_migration_dry_run.json](acceptance/duo192_prod_migration_dry_run.json)
- **現行正式服務**：`duo-engine.service`（port `18747`，`v14.0`）**未停止、未修改、未重啟**
- **副作用驗證**：隔離遷移與 `runtime19.step()` 皆為 NO-OP（`{"skills": {}, "dispatch": {}}`），0 次任務派發、0 次 LLM 呼叫、0 GPU 使用

## 2. 正式資料一致性備份

| 項目 | 實測結果 |
| --- | --- |
| 正式資料庫路徑 | `/home/augustine/.duo-research/studio.sqlite` |
| Journal 模式 | `wal`（使用唯讀 URI + SQLite Online Backup API） |
| 備份存放目錄（僅本機 `chmod 700`） | `/home/augustine/.duo192-prod-backup-20261220-202014/studio.sqlite`（`chmod 600`） |
| 備份時間 | `2026-12-20 20:20:14` |
| 檔案大小 | `24,567,808` bytes（約 23.4 MiB） |
| SHA-256 | `b387840bf333f77ba9d19c250549f93c2ee4ff7f5f3024f9b6ab36274e65c8be` |
| 備份耗時 | `0.4361s` |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | `0` 錯誤 |
| 原始資料表數量 | `43` |

## 3. 隔離遷移演練結果（v14.0 → v19.2）

- **遷移耗時**：`0.2349s`
- **資料表變化**：`43 → 50`（新增 7 張 `CREATE TABLE IF NOT EXISTS` 空表：`dispatch17`、`peer181`、`peer181_completion`、`research17_events`、`research17_hosts`、`research17_retired_sessions`、`research17_tasks`）
- **原始 43 張資料表比對**：**0 筆差異**（逐表筆數與 SHA-256 內容雜湊完全一致）
- **遷移後檢查**：`PRAGMA integrity_check = ok`、`foreign_key_check = 0`
- **關鍵資料筆數與相容性**：
  - 專案與鎖：`orch_projects=1`（`mode='read_only'`、`owner='antigravity'`，`skills=[]`，未被接管）、`orch_locks=1`、`orch_hosts=2`
  - 佇列與歷史任務：`orch_queue=47`、`agent9=21`（進行中 `0`）、`tasks117=11`、`hypotheses117=11`、`requirements116=7`、`project116=21`、`project_rounds116=4`
  - 討論紀錄：`topics114=9`、`chat114=6`
  - 排程與收據：`schedules15=3`（啟用 `2`）、`schedule_runs15=467`、`orch_events=51`、`orch_decisions=6`、`failure_receipts117=3`、`failures117=4`
  - 通知與監控：`duo_inbox=21`、`duo_luna_outbox=21`、`web_watch_seen15=10`
- **Workspace 讀取驗證**：成功回傳 1 個專案、2 個內建 Skill、5 個工具 Schema、3 筆排程（2 筆啟用）

## 4. 安全補充驗收

1. **`dispatch17` / `tool_runtime191` 僅以 `task_id` 查詢之跨專案越權驗證**：**無安全漏洞（維持 `NON_BLOCKING` 防禦深度建議）**
   - 所有外部 API（`runtime19.control`、`runtime19.artifact`、`runtime19.adopt_completed`、`dispatch17.cancel`）皆以 `WHERE project_id=? AND task_id=?` 限制範圍；5 項跨專案存取實測全部被 `ValueError` 阻擋。
   - 僅有 4 處內部查詢／更新使用 `task_id=?`（`dispatch17.py:190`、`dispatch17.py:305` [另綁定 `run_token`]、`tool_runtime191.py:137`、`tool_runtime191.py:146`），皆操作內部產生之 UUID4 hex `task_id`。
2. **缺乏 `revoke-tool` CLI 時之工具權限撤銷驗證**：**完整且有效（維持 `NON_BLOCKING` 操作便利項）**
   - 透過專案設定移除 `$.runtime19.tools191` 後，三道關卡皆即時生效：
     - 新提交 `submit_tool()` → `BLOCKED: tool has no authorization for this project`
     - 已排隊任務於 `_take()` → 拒絕領取並更新為 `FAILED`（`tool authority changed`）
     - 已領取任務於 `execute()` → 回傳 `tool validation or authorization failed`
   - HTTP API `grant-tool` 實測回傳 `BLOCKED: unsupported Runtime action`。

## 5. 回退演練與停機時間預估

| 演練情境 | 實測耗時 | 原始 43 表比對 | 完整性檢查 |
| --- | --- | --- | --- |
| 僅回退程式碼（v14.0 讀取遷移後 50 表 DB） | `0.2189s` | 0 差異 | `ok` / FK `0` |
| 完整還原備份 DB 副本 | `0.3475s` | 100% 精確一致 | `ok` / FK `0` |

- **預估正式停機時間**：**約 10–30 秒**（含停止 timer、停止 `duo-engine.service`、線上備份、切換執行路徑、啟動與健康檢查；實際 DB 備份與遷移各不到 0.5 秒）。
