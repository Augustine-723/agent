# DuoAI v19.2 Release Readiness Report

## 判斷結論：**CONDITIONAL GO（隔離環境就緒，待正式資料演練與授權後切換）**

- **候選版本**：`release/v19.2-rc`（程式碼基準 `3b0e6f3`，含 Scheduler 修補 `fd4f001`）
- **不可自行部署**：依工作限制，正式服務切換與正式資料庫操作須等待使用者明確授權。

## 檢核摘要

| 維度 | 狀態 | 證據 |
| --- | --- | --- |
| Release Audit（程式碼與 SQL） | PASS | 未發現 `RELEASE_BLOCKER`；`peer181.runnable_projects()` 已移除 `LIMIT 30` 飢餓缺陷；`orch_locks.owner_kind` 為 `NOT NULL` |
| 引擎單元測試（隔離 `HOME`） | PASS | 339 passed, 1 skipped（171.425s；`test_workflow120` 隔離 `HOME` 下 8/8 通過；整合測試 35/35 通過） |
| Authorization / `BLOCKED_APPROVAL` | PASS | `AUTONOMOUS` 為預設；`SUPERVISED` 正確阻擋未核准任務（詳見 `AUTHORIZATION_REVIEW.md`） |
| Legacy Consolidation | PASS | 維持零破壞性保留；無安全證據可整檔刪除舊模組 |
| 工具執行與安全隔離 | PASS | `native.json-summary`、`api.approved-recipe`、離線 Docker、`cli.git-version`、`mcp.memory-status` 已驗收 |
| Ubuntu Server 環境 | PASS | 磁碟 301G 可用、記憶體 7.3Gi 可用、`duo192-preview.service`（24.1M）與 `duo-engine.service`（32.1M）皆穩定 |
| 雙主機 GPU 派工 | FEATURE_BLOCKER | Host B SSH 可達，但 Host A GPU 目前有外部訓練占用；維持非阻斷隔離 |
| 正式資料庫備份與遷移演練 | PENDING_AUTH | 已完成 v19.1 隔離副本 49 張表比對與回退演練；正式 DB 演練待授權 |

## 風險與限制說明

1. **已確認非阻斷風險**：
   - `engine/runtime19.py` 的 `workspace()` 以 `ORDER BY updated DESC LIMIT 100` 讀取專案；若未來專案數超過 100，舊專案可能無法從 Workspace 直接選取（不影響 Scheduler 排程）。
   - `engine/runtime19.py` 提供 `grant-tool`，但尚未提供 `revoke-tool` CLI；撤銷需暫時透過資料庫或政策更新處理。
   - `engine/dispatch17.py`（L188）與 `engine/tool_runtime191.py`（L132, L141）部分更新／查詢僅用 `WHERE task_id=?` 而未附帶 `AND project_id=?`；因 `task_id` 為 UUID4 hex，衝突風險極低，屬防禦深度改善項。
2. **環境相依測試注意事項**：
   - `test_workflow120.py` 在未隔離 `HOME` 的情況下會讀取宿主機額度／暫停快取，導致 2 項測試失敗；正式 CI／驗證流程應固定設定臨時 `HOME`。
3. **非必要優化（Release Freeze 期間不施作）**：
   - 大規模重構舊模組（`agent9`、`studio`、`orchestrator16`、`director18`、`peer181`）。
   - 導入 v20 或平行 Orchestrator／Scheduler／資料庫。
