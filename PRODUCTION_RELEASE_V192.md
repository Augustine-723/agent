# DuoAI v19.2 Production Release Report

- **Final Status**: **`DEPLOYED`**
- **Production Version**: `v19.2`（`release/v19.2-rc @ db421e1`）
- **Previous Version**: `v14.0`（`develop/v14 @ ae2555b`）
- **Endpoint**: `http://127.0.0.1:18747/?runtime19=1`
- **Cutover Timestamp**: `2026-12-20 20:51:12`
- **Actual Downtime**: **`2.435s`**（遠低於預估 10–30 秒）
- **Receipt**: [duo192_prod_cutover_receipt.json](acceptance/duo192_prod_cutover_receipt.json)

## 1. 備份與遷移結果

- **靜止期線上備份**：SQLite Online Backup API（`0.3595s`、`24,567,808` bytes、SHA-256 `3cc305dfb59c3491b7eed3f8999a114cb4175e4ab4e3470b7ad6a0a0e4eb95fd`），僅保存於本機 `~/.duo192-cutover-backup-20261220-205112/`（`chmod 700`）。
- **Schema 遷移（v14.0 → v19.2）**：`0.4721s`，`43 → 50` 張表（新增 7 張空表：`dispatch17`、`peer181`、`peer181_completion`、`research17_events`、`research17_hosts`、`research17_retired_sessions`、`research17_tasks`）。
- **資料完整性**：原始 43 張表筆數與 SHA-256 內容雜湊 **0 筆差異**；`PRAGMA integrity_check = ok`、`PRAGMA foreign_key_check = 0`。
- **零副作用**：`runtime19.step()` 回傳 `{"skills": {}, "dispatch": {}}`，0 次非預期派發、0 次 LLM 呼叫、0 GPU 衝突。

## 2. 上線後驗收結果

- `duo-engine.service`：`active (running)`（PID `1554858`，啟動記憶體 `23.6M`），保留 `DUO_RUNTIME=orca`、`DUO_NATIVE_EDIT=0`、`DUO_ORCA_WORKSPACE` 與 `display.conf`。
- `duo-scheduler.timer`：`active`（已切換至 `v19.2` `duoctl.py schedule-tick`）。
- `duo-luna.timer`：`active`（已依原狀態恢復）。
- `http://127.0.0.1:18747/?runtime19=1`：`HTTP 200`，HTML 包含 `runtime19View` 與 `Agent Runtime`。
- `/runtime19`（`workspace`）：`final_cc_2026` 維持 `mode='read_only'`、`owner='antigravity'`、`skills=[]`、`tasks=0`。
- `/chat114`（`topics`）與 `/orchestrator16`（`quota`）：皆 `HTTP 200`。
- **關鍵筆數保留**：`orch_projects=1`、`orch_locks=1`、`orch_queue=47`、`agent9=21`、`topics114=9`、`chat114=6`、`schedules15=3`、`schedule_runs15=495`、`tasks117=11`、`hypotheses117=11`、`dispatch17=0`、`peer181=0`。

## 3. 自動回退機制實戰紀錄

切換過程中自動回退機制共正確觸發 3 次（每次皆完整還原 `v14.0` 與備份 DB 並恢復 HTTP 200）：
1. 進行中的 `research-watchdog` 於備份瞬間完成寫入（`running → ok`）→ 修正為等待 `active`/`activating`/`deactivating` 結束並確認零 `/proc/*/fd` 佔用。
2. 驗收腳本未解包 `Duo.py` 的 `{"answer": ...}` 外層 → 修正後通過。
3. 驗收腳本誤用 `/chat114` `action='list'`（正確為 `'topics'`）→ 修正後通過。

## 4. 剩餘非阻斷風險

- 雙主機實體 GPU 派工驗收維持 `FEATURE_BLOCKER`（待 GPU 閒置視窗）。
- `duo18-soak.service` 於切換前即已卸載（`Unit could not be found`），本次未干擾。
- `runtime19.workspace()` 專案查詢 `LIMIT 100`、缺乏 `revoke-tool` CLI 子命令、4 處內部 SQL 僅用 `task_id=?`（無漏洞，已驗證）。
- 本機備份與自動回退保存的 `studio.sqlite.v192-failed-*` 檔案留存於 `~/.duo-research/` 與 `~/.duo192-cutover-backup-*`，待觀察穩定後可由使用者決定清理。
