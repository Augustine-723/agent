# DuoAI v19.2 Release Blockers Classification

分類定義：`RELEASE_BLOCKER`（影響正式上線安全性、資料完整性或核心流程）、`FEATURE_BLOCKER`（特定進階能力未完成驗收，不阻礙核心服務）、`NON_BLOCKING`（潛在風險或營運便利項）、`DEFERRED`（刻意延後至後續版本）。

| ID | 分類 | 項目 | 證據與說明 | 處置建議 |
| --- | --- | --- | --- | --- |
| RB-01 | RELEASE_BLOCKER（待授權門檻） | 正式資料庫備份與遷移演練尚未執行 | 僅完成 v19.1 隔離 Sandbox 副本（49 張表）備份與回退演練；尚未取得正式資料庫唯讀存取與備份授權 | 取得授權後依 `PRODUCTION_MIGRATION_DRY_RUN.md` 執行 |
| RB-02 | RELEASE_BLOCKER（已修復） | Scheduler 專案飢餓缺陷（>30 專案） | `peer181.tick_all()` 與 `runtime19.step()` 曾依賴 `dashboard()`（`LIMIT 30`）；已於 `fd4f001` 修復並通過測試 | 已結案 |
| FB-01 | FEATURE_BLOCKER | 雙主機實體 GPU 派工驗收 | Host B SSH 可達，但 Host A GPU（RTX 2060 SUPER）目前有外部作業占用（4791 / 8192 MiB） | 等待閒置視窗再驗收；不中斷外部訓練 |
| FB-02 | FEATURE_BLOCKER | 一般化自主修改 Repo 與發布（非限定函式） | v19.2 pilot 由操作員套用並提交 `fd4f001` | 後續版本建立版本固定 patch adapter |
| FB-03 | FEATURE_BLOCKER | 互動式 Terminal／完整檔案管理整合進三區 Workspace | 目前 Workspace 僅提供已驗證工具產物檢視，其餘需切換回原有工作台 | 後續版本漸進整合 |
| NB-01 | NON_BLOCKING | `runtime19.workspace()` 專案查詢 `LIMIT 100` | `engine/runtime19.py:188`；超過 100 個專案時舊專案將不在列表中（Scheduler 不受影響） | 專案數成長後改用分頁或依 `project_id` 獨立查詢 |
| NB-02 | NON_BLOCKING | 缺乏 `revoke-tool` CLI 子命令 | `engine/runtime19.py` 僅有 `grant-tool` | 下個維護版本補齊對稱撤銷命令 |
| NB-03 | NON_BLOCKING | `dispatch17`／`tool_runtime191` 部分 SQL 僅以 `task_id` 查詢 | `task_id` 為 UUID4 hex，無實際碰撞風險 | 未來維護時順手補上 `AND project_id=?` |
| NB-04 | NON_BLOCKING | `test_workflow120.py` 受宿主機 `HOME` 額度狀態影響 | 未隔離 `HOME` 時 2 項失敗，隔離 `HOME` 時 8/8 通過 | 驗證指令固定使用臨時 `HOME` |
| NB-05 | NON_BLOCKING | 跨專案排程公平性 | `peer181.runnable_projects()` 固定依 `ORDER BY p.project` 選取 | 多專案同時高負載時再導入公平輪詢 |
| NB-06 | NON_BLOCKING | CLI 收據缺少每輪 Token 用量 | 目前僅記錄嘗試次數與耗時 | 後續依供應商 CLI 輸出支援度補齊 |
| DF-01 | DEFERRED | 舊模組（`agent9`、`studio`、`orchestrator16`、`director18`）淘汰與遷移 | 仍有 HTTP／CLI／Timer／既有資料相依，無安全刪除證據 | 待舊任務排空與資料適配器完成後評估 |
| DF-02 | DEFERRED | 正式自我進化服務（常駐） | 目前採單次受控 pilot，不常駐 | 維持關閉 |

## 結論

**無程式碼層級的 `RELEASE_BLOCKER`。** 唯一剩餘的上線前門檻是取得授權後執行正式資料庫備份與遷移演練（`RB-01`）。
