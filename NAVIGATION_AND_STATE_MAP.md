# Navigation & State Map — DuoAI Unified Workspace

## Navigation Map (No Internal Names Exposed)

| Group | User-Facing Label | Target Handler | Underlying Route / API |
| --- | --- | --- | --- |
| 工作區 | 對話 | `open()` | `/runtime19` (`workspace`, `submit`, `control`, `configure-models`) |
| 工作區 | 討論與檔案 | `close('talk')` | `window.goTab('talk')` (`/chat114`) |
| 工作區 | Terminal 與 Git | `close('agent8')` | `window.goTab('agent8')` (`/agent9`) |
| 研究與資源 | 研究任務 | `close('studio')` | `window.goTab('studio')` (`/studio`) |
| 研究與資源 | 審查與證據 | `close('evidence')` | `window.goTab('evidence')` |
| 研究與資源 | 主機與資源 | `close('orchestrator16')` | `window.goTab('orchestrator16')` (`/orchestrator16`) |
| 研究與資源 | 額度與用量 | `close('usage')` | `window.goTab('usage')` (`/usage`) |

## Shared State (Single Source of Truth)
- **Project selection & authorization**: `orch_projects` via `/runtime19` (`workspace`).
- **Conversation & task state**: `dispatch17` via `/runtime19` (`submit`, `control`).
- **Model preferences & provider allowlist**: `orch_projects.config` (`dispatch17.agents`, `runtime19.model_defaults`).
- **Quota snapshot**: `orchestrator16.quota_status()` (15s UI TTL cache; authoritative `force=True` on dispatch).
- **Polling ownership**: When `main[data-runtime19]='true'`, legacy `poll114` pauses; `ui19.js` polls conditionally only when tasks are `QUEUED`/`DISPATCHED`/`RUNNING`.
- **Duplicate stores created**: **0**.
