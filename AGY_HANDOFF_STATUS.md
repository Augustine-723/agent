# AGY Handoff Status — DuoAI v19.2 Release Candidate

## 1. 接手時的 Git 狀態

- 工作目錄：`/home/augustine/DuoAI-v19.2-rc`
- 分支：`release/v19.2-rc`（基於 `develop/v19.2`，未覆蓋 `develop/v19.2`）
- 基準 Commit：`3b0e6f3`（包含 Scheduler 修補 `fd4f001` 與 v19.2 dogfooding 證據 `3747826`）
- 工作樹狀態：乾淨（接手時無未提交變更）
- 隔離預覽服務：`duo192-preview.service`（`http://127.0.0.1:18763/?runtime19=1`），HTTP 200，記憶體 `24.1M`
- 遠端 `origin`（`https://github.com/Augustine-723/agent.git`）接手時僅有：`develop/v14` (`18ca31d`)、`develop/v17` (`3f6a9de`)、`feat/dual-host-research-v3` (`88ddc4e`)、`main` (`ae2555b`)

## 2. 已閱讀文件與收據

- v19.2 核心交接：`DOGFOODING_V192_REPORT.md`、`ANTIGRAVITY_REPLACEMENT_GAP.md`、`ADAPTIVE_ROUTING_ACCEPTANCE.md`、`QUOTA_LIFECYCLE_ACCEPTANCE.md`、`SELF_EVOLUTION_PILOT.md`、`PRODUCTION_READINESS_V192.md`、`MIGRATION_AND_ROLLBACK.md`、`acceptance/duo192_runtime_receipts.json`
- 架構與基線：`ARCHITECTURE_AUDIT_V19.md`、`ARCHITECTURE_CONSOLIDATION_V191.md`、`SAFE_PRUNING_REPORT.md`、`TOOL_RUNTIME_SPEC.md`、`FUNCTIONAL_PARITY_REPORT.md`、`LEGACY_MIGRATION_REPORT.md`、`RUNTIME_V19_DEPLOYMENT.md`、`MODULE_INVENTORY.md`、`REGRESSION_BASELINE.md`、`CONSOLIDATION_PLAN.md`、`DESIGN_PRINCIPLES.md`、`DEPENDENCY_MAP.md`
- 原始碼審查：`engine/peer181.py`、`engine/runtime19.py`、`engine/dispatch17.py`、`engine/tool_runtime191.py`、`engine/research17.py`、`engine/scheduler15.py`、`engine/agent_protocol19.py`、`engine/skills19.py`、`engine/ui19.js`、`engine/orchestrator16.py`（部分）、`engine/test_readiness192.py`、`engine/test_runtime19.py`、`engine/test_tool_runtime191.py`、`engine/test_workflow120.py`

## 3. 已確認的實作與驗收

- **Scheduler 修補 (`fd4f001`)**：`peer181.runnable_projects()` 已取代 `dashboard()`（`LIMIT 30`）作為 `peer181.tick_all()` 與 `runtime19.step()` 的選取來源；SQL 條件與 `research17.managed()` 一致。
- **Schema 檢查**：`orch_locks.owner_kind` 為 `TEXT NOT NULL`，因此 `owner_kind != 'duo'` 不會受 NULL 值漏濾影響。
- **Autonomous by Default**：`runtime19.project()`、`peer181.start()` 預設均為 `AUTONOMOUS`，對應 `dispatch17.approval_state='SCOPED'` 與 `QUEUED` 狀態；`zzz-live-readiness` 停在 `BLOCKED_APPROVAL`（`attempts=0`）係因該專案設定為 `SUPERVISED`。
- **迴歸測試**：
  - 整合測試（`tests/`）：35 passed（20.962s）
  - 引擎測試（`engine/`，隔離 `HOME`）：339 passed, 1 skipped（171.425s，實跑驗證；未隔離 `HOME` 時 `test_workflow120` 會有 2 項因讀取宿主機額度／狀態而失敗，隔離 `HOME` 下 8/8 全部通過）
- **主機與環境（唯讀檢查）**：
  - Host A `duo-engine.service`（18747）正常運作（32.1M），未干擾。
  - Host A `duo18-soak.service` 正常運作，未干擾。
  - Host A GPU（RTX 2060 SUPER）目前有外部作業占用（4791 / 8192 MiB），未干擾。
  - Host B（`rtx4060-worker`）唯讀 SSH 可達。
  - 磁碟剩餘 301G（使用率 18%），記憶體總計 31Gi（可用 7.3Gi）。
  - CLI 工具 `codex`、`agy`、`git`、`docker`、`tmux` 均就緒。

## 4. 本次實際修改

- 原始碼：**無修改**（Release Freeze 期間未發現需要更動程式邏輯的 `RELEASE_BLOCKER`，保留 `3b0e6f3` 既有驗收收據一致性）。
- 完成正式資料庫唯讀 Online Backup（保存於本機 `~/.duo192-prod-backup-20261220-202014/studio.sqlite`，未上傳 Git）、隔離 `v14.0 → v19.2` 遷移演練、回退演練與兩項安全補充驗證。
- 新增／更新交付文件與去識別收據：
  - `acceptance/duo192_prod_migration_dry_run.json`
  - `AGY_HANDOFF_STATUS.md`
  - `RELEASE_READINESS_V192.md`
  - `RELEASE_BLOCKERS.md`
  - `AUTHORIZATION_REVIEW.md`
  - `PRODUCTION_MIGRATION_DRY_RUN.md`
  - `PRODUCTION_DEPLOYMENT_PLAN.md`
  - `DAILY_USAGE_GUIDE.md`

## 5. 正式上線狀態與剩餘事項

- **正式上線狀態：`DEPLOYED`**（2026-12-20 20:51:12，實際停機 `2.435s`，正式服務 `duo-engine.service` 與 `duo-scheduler.service` 已切換至 `release/v19.2-rc @ db421e1`，port `18747` HTTP 200，詳見 `PRODUCTION_RELEASE_V192.md` 與 `acceptance/duo192_prod_cutover_receipt.json`）。
- 雙主機實體 GPU 派工驗收（`FEATURE_BLOCKER`：Host A GPU 目前有外部占用，不干擾現有訓練）。
- `runtime19.py` 缺乏 `revoke-tool` CLI 子命令（`NON_BLOCKING`，現有撤銷機制已驗證有效）。
- 跨專案排程公平性（目前依 `project_id` 字典序選取，`NON_BLOCKING`）。

## 6. 下一個 Agent 可直接接續的指令

```bash
cd ~/DuoAI-v19.2-rc
git status -sb && git log -n 5 --oneline
# 若需重跑測試（務必隔離 HOME，避免讀取宿主機額度快取）
TMPH=$(mktemp -d)
HOME="$TMPH" ~/DuoAI-dev/.venv/bin/python -m unittest discover -s engine -p 'test_*.py'
HOME="$TMPH" ~/DuoAI-dev/.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
rm -rf "$TMPH"
# 若使用者授權正式切換，請依 PRODUCTION_DEPLOYMENT_PLAN.md 執行
```
