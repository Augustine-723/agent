# Duo 可移植雙機研究架構（Host A Controller + Remote GPU Worker）

本文件定義一套**與單一專案、單一硬體脫鉤**的雙機 AI 研究編排架構。更換 Ubuntu 主機（無論新機是否具備獨立顯卡）或切換至新研究專案時，只需更新 `config/hosts.yaml` 並執行新主機安裝腳本即可完整復原。

## 1. 系統拓撲與角色邊界

架構採用\*\*單一控制端（Single Controller）＋ 獨立運算節點（Independent Workers）\*\*設計，主機之間不進行跨機梯度同步，所有協調透過 Tailscale、SSH、Git 與 `rsync` 完成。

| 層級 | 元件 | 職責 | 不負責的項目 |
| :--- | :--- | :--- | :--- |
| **常駐編排層** | Host A `duo-engine`、`duo-scheduler`、`duo-luna` | 任務佇列、60s 唯讀巡檢、`/health15` 狀態彙總、Discord 告警與事件喚醒 | 不直接長時阻塞跑訓練、不內建重型 IDE |
| **短程執行層** | Host A `agy` / `codex` CLI | 實驗規劃、寫碼改檔、L0/L1/L2 Preflight、丟進 `tmux`、完成後解析結果與 Promotion Gate | 不長時間等待訓練結束（單次呼叫 < 5 分鐘） |
| **長程運算層** | Host A / Host B 命名 `tmux` | 實際 GPU 訓練、環境 rollout、平行評估、原子寫入 `status.json` | 不反向控制 Duo 或修改凍結規範 |
| **人工介入介面** | VS Code Remote-SSH + Zen UI + Discord | 複雜除錯、看 diff、審核高風險變更與高風險或正式部署模型晉級 | 不需保持 GUI 開啟以維持夜間排程 |

## 2. 可移植設定層：`config/hosts.yaml`

所有與硬體、路徑、帳號、網路相關的參數統一收斂到 `~/DuoAI-dev/config/hosts.yaml`；**嚴禁寫死在程式碼或 Prompt 中，也嚴禁將私鑰、密碼或 Token 寫入此檔**。

```yaml
schema_version: 1

defaults:
  poll_interval_sec: 60
  ssh_connect_timeout_sec: 5
  cmd_timeout_sec: 10
  offline_grace_polls: 2
  stale_status_sec: 1800
  alert_cooldown_sec: 1800
  status_max_age_hours: 24

hosts:
  host_a:
    display_name: "Ubuntu 控制端"
    transport: local
    workdir: "~/research_workspace"
    conda_sh: "~/miniconda3/etc/profile.d/conda.sh"
    conda_env: "ml_env"
    runs_glob: "runs/*/status.json"
    nvidia_smi: "nvidia-smi"
    watch_tmux_prefixes: ["exp_", "train_", "eval_"]
    lock_file: ".agent.lock"
    gpu:
      enabled: true
      device_id: "0"
      max_concurrent_jobs: 1
    env_unset: ["SDL_VIDEODRIVER", "SDL_AUDIODRIVER"]
    role_tags: ["control", "learner", "eval"]
    disk_warn_free_gb: 20

  host_b:
    display_name: "遠端 GPU 算力機"
    transport: ssh
    ssh_alias: "gpu-worker"
    workdir: "~/research_worker"
    conda_sh: "~/miniconda3/etc/profile.d/conda.sh"
    conda_env: "ml_env"
    runs_glob: "runs/*/status.json"
    nvidia_smi: "/usr/lib/wsl/lib/nvidia-smi"
    watch_tmux_prefixes: ["exp_", "train_", "eval_"]
    lock_file: ".agent.lock"
    gpu:
      enabled: true
      device_id: "0"
      max_concurrent_jobs: 1
    env_unset: ["SDL_VIDEODRIVER", "SDL_AUDIODRIVER"]
    role_tags: ["learner", "rollout", "eval", "ablation"]
    disk_warn_free_gb: 25
    offline_hint: "請確認遠端主機電源與 WSL2 keep-alive 仍在執行"
```

**換機彈性**：若新 Ubuntu 主機不含獨顯，僅需將 `host_a.gpu.enabled` 設為 `false`、`host_a.role_tags` 設為 `["control"]`，排程器實作並通過驗收後，GPU 任務才可派發至 `host_b`。

## 3. 受控宿主機模式（`host_research` Runner）與護欄

Duo 保留原有 Docker 沙盒處理一般未受信任任務，另為註冊研究專案提供白名單化的 `backend: "host_research"`，並強制執行 4 項安全與穩定護欄：

1. **工作目錄白名單**：僅允許操作 `hosts.yaml` 註冊之 `workdir`，禁止跨目錄寫入。
2. **目錄互斥鎖（`.agent.lock`）**：寫入檔案或啟動新實驗前檢查 `workdir/.agent.lock`（含 `owner`、`pid`、`run_id`、`updated_at`）。若偵測到手動 `agy` 或其他工作階段持有鎖，Duo 自動轉為 `paused_lock` 避讓，避免雙 Agent 競爭寫入。
3. **凍結檔案與程序所有權保護**：啟動前核對專案凍結評估腳本與依賴清單的 SHA-256；僅允許停止已登記且確認取代的 `run_id` 對應 `tmux` session，禁止任何廣域 `pkill`。
4. **跨主機同步原則**：程式碼走 Git；大型資料集與模型權重透過 `rsync`（先 `--dry-run`、禁止 `--delete`）傳送並驗證 SHA-256。

## 4. Launch → Watch → Wake 非同步狀態機

所有長時實驗統一拆成三個非同步階段，徹底消除 CLI 長時間阻塞與假死風險：

### 狀態流轉

`PLANNED` → `LAUNCHING` → `WATCHING` →（`COMPLETE` ｜ `FAILED` ｜ `HOST_OFFLINE`）→ `WAKING_ANALYZE` →（`DONE` ｜ `NEXT_RUN` ｜ `BLOCKED_FOR_USER`）

### 統一狀態檔協議（`runs/<run_id>/status.json`）

每個實驗透過統一的 wrapper 啟動（`set -euo pipefail` + `tee` 保留真實 exit code），並以「寫入 `status.json.tmp` 再 `mv`」原子更新狀態：

```json
{
  "run_id": "exp_2026_001",
  "host": "host_b",
  "tmux_session": "exp_2026_001",
  "state": "COMPLETE",
  "exit_code": 0,
  "started_at": "2026-12-20T10:00:00+08:00",
  "updated_at": "2026-12-20T11:30:00+08:00",
  "log_path": "runs/exp_2026_001/train.log",
  "artifacts": ["runs/exp_2026_001/metrics.json"]
}
```

### 三階段對接 Duo 服務

| 階段 | 觸發來源 | Token 消耗 | 核心動作 |
| :--- | :--- | :---: | :--- |
| **Launch** | `duo-engine` 派發短程 `agy`/`codex` CLI | 低（單輪） | 跑 L0/L1/L2 Preflight、驗證 GPU 與輸入張量、丟進命名 `tmux`、以 JSON Schema 回傳 `run_id` 與 `status_path` 後立即結束 |
| **Watch** | `duo-scheduler.timer` 每 60s 執行 `engine/watch_hosts.py` | **0** | 單次本機 / SSH 唯讀探針（`stdin=DEVNULL`、防抖 `offline_grace_polls=2`）；寫入 `state/hosts_watch_state.json` 與事件檔 |
| **Wake** | Watch 偵測到 `COMPLETE` / `FAILED` | 低（事件觸發） | 拉回結果並比對 baseline 決定 Promotion Gate；符合核准佇列則續派下一輪，需拍板或失敗則推送 `/health15` 與 `duo-luna` Discord |

### 遠端主機離線處理原則

* 單次 SSH 失敗僅計數，連續達 `offline_grace_polls`（預設 2 次）才判定 `HOST_OFFLINE`。
* 離線期間**保留既有任務追蹤清單**（不誤報 `TMUX_ENDED`），且**不影響 Host A 本地任務**。
* 離線告警受 `alert_cooldown_sec`（預設 30 分鐘）節流；恢復連線時自動發送單次 `HOST_RECOVERED`。

## 5. 新主機接管與災難復原清單

更換 Ubuntu 主機時，Host B（遠端算力機）幾乎不需更動，只需在 Host A 完成以下 5 步：

1. **執行安裝腳本**：在新 Ubuntu 執行 `bootstrap_new_ubuntu_host.sh`，自動完成基礎套件、Tailscale、SSH 金鑰、Miniconda、Duo 程式碼與 `systemd` unit 檔生成（自動套用新主機的 `$USER` 與 `$HOME`）。
2. **綁定網路與免密碼登入**：新機登入 Tailscale（若沿用原網域，先在 Tailscale Admin 移除舊機），並將新產的 `~/.ssh/agy_worker_ed25519.pub` 加入 Host B 的 `~/.ssh/authorized_keys`。
3. **還原機密與狀態（不進 Git 的資料）**：從舊機備份移入 `.env`（Discord / API 設定）、SQLite 記憶庫、`~/.duo-research/chrome-profile`；於新機重新登入 `agy` 與 `codex` CLI。
4. **調整 `config/hosts.yaml`**：依新機是否有獨顯與實際工作目錄微調 `host_a` 區塊，並以 `python3 -m engine.watch_hosts --once` 驗收雙機探針。
5. **啟用常駐服務**：`systemctl enable --now` 啟動 `duo-engine`、`duo-desktop`、`duo-scheduler.timer` 與 `duo-luna.timer`，確認 `/health15` 與 Discord 告警正常。
## 6. v3 執行契約

- `gpu.enabled` 為正式欄位，`gpu_expected` 僅為舊版相容鏡像，兩者不一致時拒絕派工。
- GPU 資源由 Controller 排程器分配；在目標主機以原子 `flock` 取得 GPU slot，鎖由實際運算程序持有至退出。工作目錄寫入鎖與 GPU 鎖分離，巡檢不持寫入鎖。禁止只依 PID 或鎖檔時間判斷所有權。
- Host B 支援 learner；Host A 無 GPU 時不得將 GPU-only 工作派往 Host A。CPU 任務不占 GPU slot。
- HOST_OFFLINE 是連線狀態，不是實驗終止狀態；恢復後以原 run_id 對帳，不自動重跑。
- Launch 需以 run_id 去重；Wake 事件以 run_id + terminal state 去重，結果匯入成功才確認事件。RUNNING 定期更新 heartbeat；失去 heartbeat 先標記 UNKNOWN 並調查。
- COMPLETE 只代表程序成功且必要產物存在，不代表通過 Promotion Gate。研究範圍內的可逆模型晉級可自動執行，正式部署或不可逆操作需核准。
- Ponytail 為偏好而非硬限制；允許有證據支持的重構、依賴、排程與平行化，記錄成本、效益、測試及回退。
- 本文件為目標契約，並非已驗證 engine 實作。啟用服務前須核對實際分支支援 schema、鎖、事件去重與狀態協議。
