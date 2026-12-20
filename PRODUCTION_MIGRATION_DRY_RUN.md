# Production Migration Dry Run Guide & Evidence

## 1. 目前狀態

- **已完成**：以 v19.1 隔離 Sandbox 資料庫（唯讀來源）進行一致性線上備份、v19.2 與回退版本（`4d6eca6`）雙副本還原、SQLite `integrity_check` 以及 **49 張資料表** 內容比對（全數一致，詳見 `MIGRATION_AND_ROLLBACK.md` 與 `acceptance/duo192_runtime_receipts.json`）。
- **尚未執行（等待明確授權）**：正式資料庫（目前由 `duo-engine.service` 使用）的唯讀存取、一致性備份與遷移演練。

## 2. Schema 相容性確認

- `v19.2`（`3b0e6f3`）相比 `v19.1`（`4d6eca6`）**未新增或修改任何資料表結構**，不改寫既有 Task ID／Session ID，亦不需要 backfill。
- 若從 `v14.0`（現行 `duo-engine.service`）升級至 `v19.2`，新增功能資料表（如 `dispatch17`、`peer181`、`peer181_completion`、`research17_*`）皆採 `CREATE TABLE IF NOT EXISTS` 延遲初始化，不會覆蓋既有 `v14` 資料表。

## 3. 取得授權後的標準演練步驟（Dry Run）

1. **唯讀一致性備份**（不中斷正式服務、不複製憑證）：
   ```bash
   SRC="$HOME/<prod-state>/studio.sqlite"
   BAK="$HOME/.duo192-dryrun-$(date +%Y%m%d-%H%M%S)/studio.sqlite"
   mkdir -p "$(dirname "$BAK")"
   python3 -c "import sqlite3; s=sqlite3.connect('file:$SRC?mode=ro', uri=True); d=sqlite3.connect('$BAK'); s.backup(d); d.close(); s.close()"
   sha256sum "$BAK"
   ```
2. **建立隔離測試目錄與完整性檢查**：
   ```bash
   STATE="$(mktemp -d "$HOME/.duo192-migration-test.XXXXXX")"
   cp "$BAK" "$STATE/studio.sqlite"
   sqlite3 "$STATE/studio.sqlite" "PRAGMA integrity_check;"
   ```
3. **以 v19.2 程式碼啟動隔離唯讀驗證**（不啟動排程器派發真實模型任務）：
   ```bash
   ~/DuoAI-dev/.venv/bin/python ~/DuoAI-v19.2-rc/engine/runtime19.py \
     --dev-state "$STATE" --port 18764 workspace <<< '{}'
   ```
4. **資料表內容比對**：逐表比對備份前後所有既有資料表列數與雜湊。
5. **回退驗證**：將另一份副本以原版程式碼開啟，確認 `integrity_check` 通過且舊任務紀錄可讀。
6. **保留備份、清除暫存敏感副本**。

## 4. 回退條件與注意

- 若 `v19.2` 期間曾建立 `tool191` 或 `runtime19` 的排隊任務，回退至舊版程式碼前須先暫停或取消該類排隊任務（舊版無 `tool191` claim guard）。
- 既有已完成之任務與收據可保留在 SQLite 中，不影響舊版讀取。
