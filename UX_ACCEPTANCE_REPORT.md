# UX Acceptance Report

## Status: **READY FOR USER UX ACCEPTANCE** (Production `18747` Untouched)

- **Branch**: `refactor/ia-semantic-workspace`
- **Isolated Preview**: `http://127.0.0.1:18772/?runtime19=1`
- **Production (`18747`)**: Untouched (no deploy, no restart, no DB mutation)

## Automated Validation Results

- **JS Syntax**: `node --check engine/ui19.js && node --check engine/ui114.js` → **PASS**
- **Python Unit & Integration Tests**: `test_orchestrator16`, `test_runtime19`, `test_scheduler15`, `test_ui15` → **36/36 OK (25.1s)** (includes `test_workspace_inspect_readonly_and_secret_filtering` & Watchdog `DONE`/utility-process regression tests)
- **Playwright 10-View & Alias Audit** (`1440×900` Light/Dark + `390×844` Mobile):
  - `console_errors`: `[]`
  - `page_errors`: `[]`
  - `duplicate_ids`: `{}`
  - `overflow_1440`: `{}`
  - `overflow_390`: `{}` (fixed `files` mobile overflow; verified `390/390`, `overflow: false`)
  - `alias_results`: **7/7 `true`** (`talk`, `agent8`, `studio`, `experiment`, `library`, `orchestrator16`, `usage`)
  - `activity_default_collapsed`: **`true`**
  - `activity_persists_open`: **`true`** (verified across `page.reload()`)
  - `topbar_has_global_refresh`: **`false`**
  - `files_loaded`: **`true`** (live `DUO_HANDOFF.md` preview verified)
  - `terminal_policy_shown`: **`true`**
  - `git_checked`: **`true`** (honestly detects non-git directory `/home/augustine/final_CC_2026`)
  - `research_subtabs_ok`: **`true`**
  - `cmdk_ok`: **`true`**
  - `hosts_requests_on_load` / `hosts_requests_after_wait`: **`1` / `1`** (zero duplicate polling)
  - `readonly_notice_ok`: **`true`**

## Screenshots (`ia_screenshots/`)

- `ia_conversation_light_1440.png` / `ia_conversation_dark_1440.png` / `ia_conversation_light_390.png`
- `ia_files_light_1440.png` / `ia_files_dark_1440.png` / `ia_files_light_390.png`
- `ia_terminal_light_1440.png`
- `ia_git_light_1440.png`
- `ia_research_light_1440.png` / `ia_research_dark_1440.png`
- `ia_hosts_light_1440.png` / `ia_hosts_dark_1440.png` / `ia_hosts_light_390.png`
- `ia_models_light_1440.png`
- `ia_settings_light_1440.png`

## Honest Remaining Limitations

1. **Interactive PTY shell in browser**: Intentionally disabled over HTTP for least-privilege safety; `terminal` shows read-only working directory, `tmux`, and local processes.
2. **Git repository binding for `final_CC_2026`**: `/home/augustine/final_CC_2026` itself is not a Git repository (the repo is `/home/augustine/final_CC_git`), so `git` honestly reports "尚未綁定 Git repository" until `git_repo` is configured to point to `/home/augustine/final_CC_git`.
3. **Inline `chat114` transcript rendering**: Thread selector reads existing `chat114` topics cleanly; opening full multi-model legacy transcript currently routes through the `多模型歷史` shortcut rather than rewriting `chat114`'s streaming renderer.
4. **Long project name clipping in narrow left rail**: `final_CC_2026 · Intersection-v0` visually clips the `RO` tag inside the `216px` left rail button (full name and `read_only` remain visible via `title` tooltip and `.dw-topbar`).
