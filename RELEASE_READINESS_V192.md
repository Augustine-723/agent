# DuoAI v19.2 Release Readiness Report

## 判斷結論：**GO（待使用者明確授權後執行正式切換）**

- **候選版本**：`release/v19.2-rc`（程式碼基準 `3b0e6f3`；文件與演練收據已更新）
- **正式切換仍需授權**：依工作限制，Agent 未修改現行 `duo-engine.service` 或正式資料庫。

## 檢核摘要

| 維度 | 狀態 | 證據 |
| --- | --- | --- |
| Release Audit（程式碼與 SQL） | PASS | 無 `RELEASE_BLOCKER`；`peer181.runnable_projects()` 已修復 `LIMIT 30` 飢餓缺陷；`orch_locks.owner_kind` 為 `NOT NULL` |
| 正式資料庫備份與隔離遷移演練 | PASS | 唯讀 Online Backup API（0.4361s，23.4 MiB，43 表，`integrity_check=ok`）；遷移至 50 表（0.2349s），原 43 表雜湊 **0 差異**，NO-OP 無副作用（[收據](acceptance/duo192_prod_migration_dry_run.json)） |
| 回退演練 | PASS | v14.0 讀取遷移後 50 表 DB（0.2189s，原 43 表 0 差異）；完整還原備份副本（0.3475s，100% 精確一致） |
| 安全補充驗收 | PASS | 跨專案 `task_id` 越權驗證全數阻擋（無漏洞）；無 `revoke-tool` CLI 時仍可即時撤銷工具權限並於 submit／claim／execute 三關阻斷 |
| 引擎單元測試（隔離 `HOME`） | PASS | 339 passed, 1 skipped（171.425s）；整合測試 35/35 通過 |
| Authorization / `BLOCKED_APPROVAL` | PASS | `AUTONOMOUS` 為預設；`SUPERVISED` 正確阻擋未核准任務；既有 `antigravity` 專案維持 `read_only` |
| Ubuntu Server 環境 | PASS | 磁碟 301G 可用、記憶體 7.3Gi 可用、`duo192-preview.service`（24.1M）與 `duo-engine.service`（32.1M）穩定 |
| 雙主機 GPU 派工 | FEATURE_BLOCKER | Host B SSH 可達，但 Host A GPU 目前外部占用；維持隔離，不干擾現有訓練 |

## 預估停機時間

- **10–30 秒**（DB 備份 0.44s、遷移 0.23s、回退還原 0.35s，主要時間為 systemd 停止／啟動與健康檢查）。

## 剩餘非阻斷風險

- `runtime19.workspace()` 專案查詢 `LIMIT 100`（不影響 Scheduler 排程）。
- 缺乏 `revoke-tool` CLI 子命令（目前撤銷機制已驗證有效，僅屬操作便利缺口）。
- 4 處內部 SQL 僅用 `task_id=?`（無跨專案越權漏洞，屬防禦深度改善項）。
- 跨專案排程公平性與 CLI 收據 Token 用量欄位。
- `test_workflow120.py` 在未隔離 `HOME` 時受宿主機額度快取影響。
