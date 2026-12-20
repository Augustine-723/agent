# Functional Parity Matrix

| Capability | Baseline (`9ef1e89`) | Consolidated (`refactor/ia-semantic-workspace`) | Status |
| --- | --- | --- | --- |
| Multi-project switching & creation | `.dw-rail` | `.dw-rail` | **Preserved** |
| Read-only project enforcement | `runtime19` | `runtime19` + `files`/`git` read-only guards | **Preserved & Strengthened** |
| Task submission, model/effort/mode override | `conversation` | `conversation` | **Preserved** |
| Historical `chat114` topics access | Separate `talk` nav item | Integrated thread selector + `多模型歷史` shortcut | **Consolidated** |
| Project file browsing & text preview | Missing in unified shell | `files` (`workspace-files` / `workspace-preview`) | **Added (Read-only Safe)** |
| Working dir, `tmux`, process status | Misrepresented as `agent8` | `terminal` (`workspace-terminal`) | **Corrected (Least Privilege)** |
| Git status, branches, log, diff stat | Misrepresented as `agent8` | `git` (`workspace-git`) | **Corrected (Read-only)** |
| Research jobs & paired CSV/Py experiments | Split (`studio`, `experiment`) | Unified `research` (`研究任務` \| `配對實驗`) | **Consolidated** |
| Evidence & review | `evidence` | `evidence` | **Preserved** |
| Knowledge & BM25 search | `library` | `knowledge` | **Preserved** |
| Host connectivity, Watchdog, locks, queue | `orchestrator16` (mixed KPIs + card soup) | `hosts` (Direction D, clean connectivity vs health) | **Fixed & Consolidated** |
| 5h/weekly quota windows | `usage` + dup KPI on Hosts | `models` (single canonical owner) | **Consolidated** |
| Command Palette (`⌘K`) | `.dw-cmdk` | `.dw-cmdk` (updated to 10 canonical views) | **Preserved** |
| Theme toggle (Light/Dark) | `.dw-topbar` | `.dw-topbar` + `settings` | **Preserved** |
| Activity inspector | Always open (`17.75rem`) | Default collapsed, persisted in `localStorage` | **Improved** |
| Watchdog stale-log false-positive fix | Flapping `log_stalled` on `DONE` logs | `_is_training_process()` + `_latest_log_completed()` | **Fixed** |
