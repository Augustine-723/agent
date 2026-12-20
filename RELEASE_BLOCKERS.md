# DuoAI v19.2 Release Blockers Classification

分類定義：`RELEASE_BLOCKER`（影響正式上線安全性、資料完整性或核心流程）、`FEATURE_BLOCKER`（特定進階能力未完成驗收，不阻礙核心服務）、`NON_BLOCKING`（潛在風險或營運便利項）、`DEFERRED`（刻意延後至後續版本）。

| ID | 分類 | 項目 | 證據與說明 | 處置建議 |
| --- | --- | --- | --- | --- |
| RB-01 | RELEASE_BLOCKER（已結案） | 正式資料庫備份與遷移／回退演練 | 已完成真實 `studio.sqlite` 唯讀 Online Backup（43 表）、隔離遷移（50 表、原 43 表雜湊 0 差異）、v14 回退演練與 NO-OP 驗證（[收據](acceptance/duo192_prod_migration_dry_run.json)） | 已結案 |
| RB-02 | RELEASE_BLOCKER（已修復） | Scheduler 專案飢餓缺陷（>30 專案） | `peer181.tick_all()` 與 `runtime19.step()` 已於 `fd4f001` 改用 `runnable_projects()` 並通過測試 | 已結案 |
| FB-01 | FEATURE_BLOCKER | 雙主機實體 GPU 派工驗收 | Host B SSH 可達，Host A GPU（RTX 2060 SUPER）目前有外部作業占用（4791 / 8192 MiB） | 等待閒置視窗驗收；不干擾外部訓練 |
| FB-02 | FEATURE_BLOCKER | 一般化自主修改 Repo 與發布 | v19.2 pilot 由操作員套用並提交 `fd4f001` | 後續版本建立 patch adapter |
| FB-03 | FEATURE_BLOCKER | 互動式 Terminal／完整檔案管理整合進三區 Workspace | 目前 Workspace 僅檢視工具產物，其餘切換回原有工作台 | 後續版本漸進整合 |
| NB-01 | NON_BLOCKING | `runtime19.workspace()` 專案查詢 `LIMIT 100` | `engine/runtime19.py:188`；超過 100 個專案時舊專案將不在列表中（Scheduler 不受影響） | 專案成長後改用分頁查詢 |
| NB-02 | NON_BLOCKING | 缺乏 `revoke-tool` CLI 子命令 | 已實測透過設定撤銷後於 submit／claim／execute 三關即時阻擋；僅屬操作便利缺口 | 下個維護版本補齊 CLI |
| NB-03 | NON_BLOCKING | 4 處內部 SQL 僅用 `task_id=?` | 所有外部 API 皆強制 `WHERE project_id=? AND task_id=?`；5 項跨專案存取實測全數阻擋，無漏洞 | 未來維護時順手補上 `AND project_id=?` |
| NB-04 | NON_BLOCKING | `test_workflow120.py` 受宿主機 `HOME` 額度狀態影響 | 未隔離 `HOME` 時 2 項失敗，隔離 `HOME` 時 8/8 通過 | 驗證指令固定使用臨時 `HOME` |
| NB-05 | NON_BLOCKING | 跨專案排程公平性 | `peer181.runnable_projects()` 固定依 `ORDER BY p.project` 選取 | 多專案高負載時再導入公平輪詢 |
| NB-06 | NON_BLOCKING | CLI 收據缺少每輪 Token 用量 | 目前僅記錄嘗試次數與耗時 | 後續依供應商 CLI 支援度補齊 |
| DF-01 | DEFERRED | 舊模組（`agent9`、`studio`、`orchestrator16`、`director18`）淘汰與遷移 | 仍有 HTTP／CLI／Timer／既有資料相依 | 待舊任務排空與適配器完成後評估 |
| DF-02 | DEFERRED | 常駐自我進化服務 | 目前採單次受控 pilot，不常駐 | 維持關閉 |

## 結論

**無未結案之 `RELEASE_BLOCKER`。** 已具備正式上線條件（GO），等待使用者下一次明確授權執行切換。
