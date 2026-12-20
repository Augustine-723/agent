# DuoAI v19.2 Production Deployment & Rollback Plan

> **重要**：目前正式服務 `duo-engine.service`（port 18747）仍運行 `v14.0`（`~/DuoAI-dev`）。本計畫僅供使用者審核與明確授權後執行，Agent 不得自行部署。

## 1. 部署前檢查清單（Pre-Flight）

- [ ] 使用者已明確授權正式資料庫備份、遷移演練與正式切換視窗。
- [ ] 已依 `PRODUCTION_MIGRATION_DRY_RUN.md` 完成正式資料庫副本演練，且所有資料表比對一致。
- [ ] 已確認無外部進行中之關鍵訓練會受影響（`final_CC_2026`、`duo18-soak.service` 維持獨立運作）。
- [ ] 已記錄目前運作的 Commit、systemd unit 定義、啟用中的 timer 與 port。
- [ ] 已確認磁碟空間充足（目前 301G 可用）與 Host A 記憶體餘裕（目前 7.3Gi 可用）。

## 2. 建議切換步驟（Maintenance Window）

1. **保存現行狀態與備份**：對正式 `studio.sqlite` 進行一致性線上備份並記錄 SHA-256。
2. **暫停排程器 Timer**：
   ```bash
   systemctl --user stop duo-scheduler.timer
   ```
3. **停止舊版 Engine 服務**（不影響 `duo18-soak` 與外部訓練）：
   ```bash
   systemctl --user stop duo-engine.service
   ```
4. **切換程式碼版本至 `release/v19.2-rc` 核准 Commit**（或更新 `duo-engine.service` 指向獨立部署目錄）。
5. **啟動新版服務並驗證**：
   ```bash
   systemctl --user start duo-engine.service
   curl -sf http://127.0.0.1:18747/?runtime19=1 > /dev/null
   ```
6. **在隔離專案執行一次冒煙驗證**（例如讀取 Workspace API 與一個無害原生工具 `native.json-summary`）。
7. **重新啟用排程器 Timer**：
   ```bash
   systemctl --user start duo-scheduler.timer
   ```
8. **觀察 15 分鐘**：確認服務記憶體、日誌無例外錯誤、`duo-scheduler.service` 正常完成 tick。

## 3. 回退方案（Rollback）

若切換後出現無法接受的異常：

1. 立即停止 `duo-scheduler.timer` 與 `duo-engine.service`。
2. 確認無進行中的 CLI／工具子程序，並將任何新增的 `QUEUED` `tool191`／`runtime19` 任務標記為 `PAUSED` 或 `CANCELLED`（避免舊版誤領）。
3. 保留更新後的 `studio.sqlite` 副本供事後稽核；必要時還原切換前的一致性備份。
4. 將 `duo-engine.service` 切回切換前版本（`v14.0` 或先前核准版本）。
5. 重新啟動 `duo-engine.service` 與 `duo-scheduler.timer`，驗證 port `18747` 回應 HTTP 200。

## 4. 隔離預覽回退（若僅需清理測試服務）

僅停止 `duo192-preview.service`（不影響正式 `duo-engine.service` 與 `duo18-soak.service`）：

```bash
systemctl --user stop duo192-preview.service
```
