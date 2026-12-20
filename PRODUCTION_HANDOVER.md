# DuoAI Production Handover (Latest: Direction D Release)

- **最新上線狀態**：`DEPLOYED`（2026-12-21 Direction D Hybrid Professional Workspace，含 v19.3 效能最佳化與統一工作區；正式端口 `http://127.0.0.1:18747/?runtime19=1`）
- **詳見最新發布報告**：[PRODUCTION_RELEASE_DIRECTION_D.md](PRODUCTION_RELEASE_DIRECTION_D.md)
- **前一穩定正式 Commit**：`798984a`
- **本地一致性備份**：`/home/augustine/.duo-direction-d-release-backup-20261221-023739/studio.sqlite`（`SHA256: be52f0790ad871b68ea939e349f71a1599f617b5edaffdf3a6ac915dae86edce`）
- **進入 7 天 Dogfooding / Release Freeze**：暫停新功能開發與 v20。

---

# DuoAI v19.2 Production Handover & Release Freeze

- **正式上線狀態**：`DEPLOYED`（2026-12-20 20:51:12 主切換，21:05 Workspace hotfix，21:12 Unified Model Control 上線；正式端口 `http://127.0.0.1:18747/?runtime19=1`）
- **穩定正式 Commit**：`release/v19.2-rc @ 1791615`（含 `AGENTS.md` @ `0f88233` 與 `feat/v19.2-model-control` @ `4990255`；前一穩定 commit 為 `df1b776`）
- **Model Control 部署停機時間**：`0.279s`（僅重啟 `duo-engine.service`，無 DB 遷移；累計總停機 `~15.2s`）
- **自主 Git 工作流規則**：已持久化於 [AGENTS.md](AGENTS.md)
- **進入 7 天 Dogfooding / Release Freeze**：暫停新功能開發與 v20。

## 1. 服務健康與現行設定

- `duo-engine.service`：`active (running)`（port `18747`，保留 `DUO_RUNTIME=orca`、`DUO_NATIVE_EDIT=0`、`DUO_ORCA_WORKSPACE` 與 `display.conf`）
- `duo-scheduler.timer`：`active`（指向 `v19.2` `duoctl.py schedule-tick`）
- `duo-luna.timer`：`active`
- `final_cc_2026`：`mode='read_only'`、`owner='antigravity'`、`skills=[]`（持續保護，未接管）

## 2. 累計停機時間（含 3 次自動回退與最終切換）

| 次數 | 時間區間（2026-12-20） | 結果 | 預估／實測停機 |
| --- | --- | --- | --- |
| Attempt 1 | `20:49:24 → 20:49:29` | `ROLLED_BACK` | `~5s` |
| Attempt 2 | `20:50:04 → 20:50:06`, `20:50:06 → 20:50:08` | `ROLLED_BACK` | `~4s` |
| Attempt 3 | `20:50:41 → 20:50:43`, `20:50:47 → 20:50:48` | `ROLLED_BACK` | `~3s` |
| Final Cutover | `20:51:12 → 20:51:14` | **`DEPLOYED`** | **`2.435s`** |
| **累計停機時間** | — | — | **`~14.4s`** |

## 3. 四筆失敗指令調查與處置

1. **Cutover Attempt 1（`ROLLED_BACK`）**：在途 `research-watchdog` tick 於備份瞬間將 `schedule_runs15` 由 `running` 寫為 `ok` → 修正為等待 `active`/`activating`/`deactivating` 結束並確認零 `/proc/*/fd` 佔用。
2. **唯讀診斷 SQL（`no such column: host`）**：查詢 `orch_hosts` 時誤猜欄位名 → 改用實際欄位 `id, updated`。
3. **Cutover Attempt 2（`ROLLED_BACK`）**：驗收腳本未解包 `Duo.py` 的 `{"answer": ...}` 外層 → 修正解包後通過。
4. **Cutover Attempt 3（`ROLLED_BACK`）**：驗收腳本誤送 `/chat114` `action='list'`（正確為 `'topics'`）→ 修正後通過。

## 4. `duo18-soak.service` 狀態與保留證據

- `duo18-soak.service` 已於 **`2026-12-20 20:44:26`** 正常完成 8 小時執行並回報 **`PASS`**（`elapsed_hours: 8.005`, `samples: 479`, `soak18-hour-00..07` 全部 `COMPLETED`）。
- 因屬暫態 `systemd-run` 單位，正常結束後由 systemd 自動卸載。
- 完整證據保留於 `~/.duo18-soak.pjC7HE/soak18-result.json` 與 `studio.sqlite`。

## 5. 重複派發防護驗證

- `scheduler15.run_one()` 採 `BEGIN IMMEDIATE` + `UNIQUE(schedule_id, slot)`。
- `research-watchdog` 預設 `dispatch=False`（`engine/scheduler15.py:408`），上線後日誌已證實即使回報 `log_stalled` 仍 `0` 派發。
- `dispatch17` 具備 `UNIQUE(project_id, idempotency_key)` 與唯一索引 `dispatch17_project_busy`、`dispatch17_agent_busy`。

## 6. 保留之本機備份（未上傳 Git）

- `~/.duo192-prod-backup-20261220-202014`（乾跑唯讀線上備份）
- `~/.duo192-cutover-backup-20261220-204924`、`205004`、`205041`、`205112`（含正式切換備份與 systemd unit 原檔）
- `~/.duo-research/studio.sqlite.v192-failed-20261220-204924`、`205004`、`205041`

## 7. 日常使用、已知限制、恢復指令與 GPU 前置條件

- **日常使用**：詳見 [DAILY_USAGE_GUIDE.md](DAILY_USAGE_GUIDE.md)；以 DuoAI 作為主要 Agent Workspace，Codex 與 agy 為可替換執行後端。
- **已知限制**：`final_cc_2026` 維持唯讀（不可派發）；`runtime19.workspace()` `LIMIT 100`；缺乏 `revoke-tool` CLI（已有有效設定層撤銷）；雙主機實體 GPU 派工尚未驗收（`FEATURE_BLOCKER`）。
- **恢復／回退指令**：
  ```bash
  systemctl --user stop duo-scheduler.timer duo-luna.timer duo-engine.service
  BAK_DIR="$HOME/.duo192-cutover-backup-20261220-205112"
  cp -a "$BAK_DIR/studio.sqlite" "$HOME/.duo-research/studio.sqlite"
  rm -f "$HOME/.duo-research/studio.sqlite-wal" "$HOME/.duo-research/studio.sqlite-shm"
  cp -a "$BAK_DIR/duo-engine.service" "$BAK_DIR/duo-scheduler.service" ~/.config/systemd/user/
  systemctl --user daemon-reload && systemctl --user start duo-engine.service duo-scheduler.timer duo-luna.timer
  ```
- **雙主機 GPU 驗收前置條件**：Host A（RTX 2060 SUPER）與 Host B（`rtx4060-worker` / RTX 4060）均無外部訓練占用、已確認 `nvidia-smi` 與既有 GPU lock 空閒後再排程驗收。
