# Canonical Feature Ownership Matrix

| Capability | Canonical View | Backend / Store Owner | Notes |
| --- | --- | --- | --- |
| Project selection & creation | Left `.dw-rail` (`專案`) | `runtime19` (`studio.sqlite`) | Single global workspace context |
| Project identity & permission badge | `.dw-topbar` | `runtime19` | Shown once (removed duplicates in conversation header & right inspector) |
| Task execution, multi-thread selector, model override | `conversation` (`對話`) | `runtime19` + existing `chat114` | Zero second conversation store |
| File browsing & bounded text preview | `files` (`檔案`) | `orchestrator16` (`workspace-files`/`preview`) + `workspace11` rules | Symlink-safe, secret-filtering, read-only for `read_only` projects |
| Working directory, `tmux`, local processes | `terminal` (`終端機`) | `orchestrator16` (`workspace-terminal`) | No interactive PTY shell over HTTP (least privilege); zero research nav |
| Repository status, branches, log, diff stat | `git` (`Git`) | `orchestrator16` (`workspace-git`) | Read-only `git -C`; zero research nav; reports honestly when non-repo |
| Research jobs, experiment versions, paired CSV/Py | `research` (`研究與實驗`) | `studio` + `experiment` | Single inline sub-switcher (`研究任務` \| `配對實驗`) |
| Synthesis claims, proof logs, verification | `evidence` (`證據與審查`) | `evidence12` / `#evidence` | Retains topic `#heading` context |
| Cross-topic saved excerpts & BM25 search | `knowledge` (`知識與記憶`) | `memory14` / `#library` | Residual notebook heading hidden |
| Host connectivity, Watchdog health, resources, locks, queue | `hosts` (`主機與資源`) | `orchestrator16` | Zero research KPI; zero duplicate quota KPI |
| Official 5h/weekly quota windows & model settings | `models` (`模型與額度`) | `usage.py` + `routing.py` | Compact snapshot also available in collapsed Activity |
| Theme, Activity default, project permission summary | `settings` (`設定`) | `localStorage` + existing `DuoAI` stores | Links cleanly to `models` and `hosts` |
