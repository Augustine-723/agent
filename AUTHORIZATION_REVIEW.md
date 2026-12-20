# Authorization & `BLOCKED_APPROVAL` Review

## 1. 結論

`v19.2` 的授權模型符合 **Autonomous by Default** 原則，且未發現誤擋已授權任務的缺陷。先前驗收中出現的 `BLOCKED_APPROVAL` 為預期安全行為，而非 Bug。

## 2. 預設模式與狀態機檢查

| 進入點 | 預設授權模式 | 寫入 `dispatch17` 的狀態 |
| --- | --- | --- |
| `runtime19.project()` (`engine/runtime19.py:24`) | `AUTONOMOUS` | 新任務直接為 `approval_state='SCOPED'`、`state='QUEUED'` |
| `peer181.start()` (`engine/peer181.py:73`) | `AUTONOMOUS` | 新任務直接為 `approval_state='SCOPED'`、`state='QUEUED'` |
| `dispatch17.insert()` (`engine/dispatch17.py:78-84`) | 依專案 `policy["mode"]` | `AUTONOMOUS → SCOPED / QUEUED`；`SUPERVISED → PENDING / BLOCKED_APPROVAL`；`MANUAL → MANUAL / BLOCKED_APPROVAL` |

## 3. `BLOCKED_APPROVAL` 實際觸發條件

經核對 `engine/dispatch17.py` 與 `engine/peer181.py`，僅在下列情況進入 `BLOCKED_APPROVAL`：

1. 專案明確設定為 `SUPERVISED` 或 `MANUAL`（例如 `acceptance/duo192_runtime_receipts.json` 中的 `zzz-live-readiness`，其 `attempts=0` 證實排程器正確找到第一頁以外的專案，同時遵守該專案的監督核准政策）。
2. `dispatch17._take()` 執行前重檢發現專案範圍變更（`project scope changed`）或不再符合 `scope()`（非 `managed`／非 `duo`／鎖定衝突／保護專案 `final_cc_2026`）。
3. `peer181` 任務狀態回報含 `APPROVAL`／`PERMISSION` 拒絕原因。

## 4. 工具授權與撤銷檢查

- **授權**：`runtime19.grant_tool()` 僅開放本地 CLI 操作員執行，HTTP API 無法自行授予工具權限（`engine/runtime19.py:276`）。
- **執行前重檢**：`dispatch17._take()` 與 `tool_runtime191.execute()` 兩階段皆重新驗證 `authorize(db, project, key, args)`；若工具權限被撤銷，任務轉為 `FAILED`（`tool authority changed`）。
- **缺口（`NON_BLOCKING`）**：目前有 `grant-tool` CLI，但尚未提供對稱的 `revoke-tool` CLI 子命令；暫由授權設定變更或資料庫維護處理。

## 5. 安全性結論

- 模型輸出與投票不可自我提升權限或變更專案範圍。
- `orch_locks.owner_kind` 為 `TEXT NOT NULL`，`research17.managed()` 與 `peer181.runnable_projects()` 均排除非 `duo` 持有且未過期／永久的專案鎖，並永久保護 `final_cc_2026`。
- 無須放寬安全政策，也不需更動 `BLOCKED_APPROVAL` 邏輯。
