# DuoAI v19.2 Production Deployment & Rollback Plan

> **重要**：本方案已完成正式資料庫副本的隔離遷移與回退演練（詳見 [PRODUCTION_MIGRATION_DRY_RUN.md](PRODUCTION_MIGRATION_DRY_RUN.md)），但**尚未執行正式切換**。正式部署仍須等待使用者下一次明確授權。

## 1. 現行正式環境盤點（切換前基準）

- `duo-engine.service`：`~/.config/systemd/user/duo-engine.service`（port `18747`）
  - 現行程式碼：`/home/augustine/DuoAI-dev`（`develop/v14` @ `ae2555b`）
  - 保留環境變數：`DUO_RUNTIME=orca`、`DUO_NATIVE_EDIT=0`、`DUO_ORCA_WORKSPACE=/home/augustine/DuoAI-acceptance/orca-workspace`、`DUO_BROWSER_DISPLAY=:99`（drop-in）
- `duo-scheduler.timer`（每 60s）→ `duo-scheduler.service`（`/home/augustine/DuoAI-dev/engine/duoctl.py schedule-tick`）
- 正式資料庫：`/home/augustine/.duo-research/studio.sqlite`（WAL 模式，約 23.4 MiB，43 張表）
- 不得干擾之獨立服務：`duo18-soak.service`、`duo-desktop.service`、`duo-orca-dev.service`、外部 `final_CC_2026` 訓練

## 2. 切換前檢查清單（Pre-Flight）

- [ ] 使用者明確授權正式切換維護視窗。
- [ ] 確認 `agent9` 無進行中任務（Dry Run 時為 `0`），且 `duo-scheduler.service` 非執行中。
- [ ] 確認磁碟空間充足（目前 301G 可用）與記憶體餘裕（目前 7.3Gi 可用）。
- [ ] 確認目標部署目錄已檢出核准的 `release/v19.2-rc` commit，且 Python `.venv` 可用（可沿用 `/home/augustine/DuoAI-dev/.venv/bin/python`）。

## 3. 正式切換指令（授權後執行，預估停機 10–30 秒）

```bash
set -euo pipefail
TS="$(date +%Y%m%d-%H%M%S)"
BAK_DIR="$HOME/.duo192-switch-backup-$TS"
mkdir -m 700 -p "$BAK_DIR"

# 1. 停用排程器與正式引擎（排空等待）
systemctl --user stop duo-scheduler.timer
while systemctl --user is-active --quiet duo-scheduler.service; do sleep 1; done
systemctl --user stop duo-engine.service

# 2. 切換前一刻一致性線上備份（保留 WAL 一致性）
python3 - <<PY
import hashlib, sqlite3
from pathlib import Path
src = sqlite3.connect("file:$HOME/.duo-research/studio.sqlite?mode=ro", uri=True, timeout=30)
dst = sqlite3.connect("$BAK_DIR/studio.sqlite")
src.backup(dst)
dst.close(); src.close()
p = Path("$BAK_DIR/studio.sqlite")
assert sqlite3.connect(f"file:{p}?mode=ro", uri=True).execute("PRAGMA integrity_check").fetchone()[0] == "ok"
print("BACKUP_SHA256=" + hashlib.sha256(p.read_bytes()).hexdigest())
PY
cp -a ~/.config/systemd/user/duo-engine.service "$BAK_DIR/"
cp -a ~/.config/systemd/user/duo-scheduler.service "$BAK_DIR/"

# 3. 更新 systemd unit 指向核准的 v19.2 目錄（保留 port 18747 與全部環境變數）
#    WorkingDirectory=/home/augustine/DuoAI-v19.2-rc
#    ExecStart=/home/augustine/DuoAI-dev/.venv/bin/python -u /home/augustine/DuoAI-v19.2-rc/engine/Duo.py --no-browser
#    (duo-scheduler.service ExecStart 同步指向 /home/augustine/DuoAI-v19.2-rc/engine/duoctl.py schedule-tick)
systemctl --user daemon-reload

# 4. 啟動新版並健康檢查
systemctl --user start duo-engine.service
for i in $(seq 1 15); do
  curl -sf "http://127.0.0.1:18747/?runtime19=1" > /dev/null && break
  sleep 1
done
curl -sf -o /dev/null -w "HTTP=%{http_code}\n" "http://127.0.0.1:18747/?runtime19=1"

# 5. 資料完整性唯讀驗證
python3 -c 'import sqlite3; c=sqlite3.connect("file:'"$HOME"'/.duo-research/studio.sqlite?mode=ro", uri=True); print("integrity:", c.execute("PRAGMA integrity_check").fetchall(), "fk:", len(c.execute("PRAGMA foreign_key_check").fetchall()))'

# 6. 恢復排程器 Timer
systemctl --user start duo-scheduler.timer
```

## 4. 回退觸發條件

符合任一條件立即回退：
- `http://127.0.0.1:18747/?runtime19=1` 15 秒內未回應 HTTP 200。
- `PRAGMA integrity_check` 非 `ok` 或 `PRAGMA foreign_key_check` 有錯誤。
- 舊版專案／排程／討論紀錄遺失或數量異常。
- `duo-scheduler.service` 連續失敗或出現未預期例外。

## 5. 正式回退指令（實測耗時 < 1 秒 + 服務重啟）

```bash
set -euo pipefail
# 1. 停止新版服務與排程器
systemctl --user stop duo-scheduler.timer duo-engine.service

# 2. 若切換期間曾新增 tool191/runtime19 排隊任務，先暫停避免舊版誤領
#    (可選：保留新版 DB 供稽核，再還原 $BAK_DIR/studio.sqlite)
cp -a "$HOME/.duo-research/studio.sqlite" "$HOME/.duo-research/studio.sqlite.v192-failed-$(date +%Y%m%d-%H%M%S)"
cp -a "$BAK_DIR/studio.sqlite" "$HOME/.duo-research/studio.sqlite"
rm -f "$HOME/.duo-research/studio.sqlite-wal" "$HOME/.duo-research/studio.sqlite-shm"

# 3. 還原舊版 v14.0 systemd unit 並啟動
cp -a "$BAK_DIR/duo-engine.service" ~/.config/systemd/user/
cp -a "$BAK_DIR/duo-scheduler.service" ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user start duo-engine.service duo-scheduler.timer
curl -sf -o /dev/null -w "ROLLBACK_HTTP=%{http_code}\n" "http://127.0.0.1:18747/"
```

> 註：演練已證明若僅回退程式碼而不還原 DB，v14.0 仍可正常讀取遷移後的 50 張表（43 張原表 0 差異）。但為求最保守一致性，正式異常回退預設同時還原切換前備份。
