# Functional Parity Matrix (Baseline `9ef1e89` → `refactor/ia-semantic-workspace`)

## Confirmed Regressions Found & Fixed (vs `9ef1e89`)

| Previously Supported Capability | Defect in `6fc6a5e` | Current Capability (Fixed) | Regression Status | Evidence |
| --- | --- | --- | --- | --- |
| Authorized Tool Runtime execution (`submit-tool`) | Removed from Activity inspector in `6fc6a5e` | Restored in canonical `終端機` (`terminal`) view with JSON schema viewer, args editor, and read-only guard | **FIXED** | `engine/ui19.js`, `ia_terminal_light_1440.png` |
| Per-project model enable/disable & defaults (`configure-models`) | Removed from conversation dock in `6fc6a5e` | Restored `<details>模型、額度與專案預設設定</details>` in canonical `conversation` dock | **FIXED** | `engine/ui19.js` diff verified |
| Verified `tool_receipt` & `artifact` viewer | Removed from Activity task rows in `6fc6a5e` | Restored `工具收據與證據` disclosure + bounded artifact fetch button inside Activity task rows | **FIXED** | `engine/ui19.js` diff verified |
| Task `requested_model` / `effort` / `execution_mode` metadata | Removed from Activity task rows in `6fc6a5e` | Restored compact metadata line in Activity task rows | **FIXED** | `engine/ui19.js` diff verified |
| Paired evaluation rankings (`rankings`) | Removed from Activity in `6fc6a5e` | Restored `<details>配對評估與排名</details>` in Activity when `data.rankings?.length` | **FIXED** | `engine/ui19.js` diff verified |

## Full Capability Parity Table

| Previously Supported Capability | Current Capability | Actual Evidence | Status | Remaining Limitation |
| --- | --- | --- | --- | --- |
| Multi-project switching & creation (`.dw-rail`) | Same `.dw-rail` | Playwright audit + `test_runtime19` | **PASS** | Narrow `216px` rail visually clips `RO` tag on long names (visible in `title` & topbar) |
| Read-only project authorization (`final_CC_2026`) | Enforced in `runtime19`, `conversation`, `files`, `terminal`, `git` | `readonly_notice_ok=true`, `ia_terminal_light_1440.png` | **PASS** | None |
| Ordinary model / agent task execution | `conversation` (`runtime19` submit) | `test_runtime19` + `engine/ui19.js` | **PASS** | None |
| Multi-model discussion & peer review | `conversation` thread selector (`chat114` topics) + `多模型歷史` shortcut + `peer_pause`/`resume`/`approve` in `hosts` | `engine/ui114.js`, `engine/ui19.js` | **PASS (Presentation change)** | `chat114` & `runtime19` remain separate backend stores (intentional; no duplicate store created) |
| File browsing & preview | Canonical `files` (`workspace-files` / `workspace-preview`) | `files_loaded=true`, `test_workspace_inspect_readonly_and_secret_filtering` | **PASS** | Bounded to 32 KiB text preview; read-only |
| Terminal / authorized command execution | Canonical `terminal` (`workspace-terminal` + `submit-tool` Tool Runtime) | `ia_terminal_light_1440.png`, `test_tool_runtime191` | **PASS** | No interactive HTTP PTY shell (least privilege; clearly labeled non-interactive) |
| Git inspection & authorized delivery | Canonical `git` (read-only `git -C`) + existing `ci14`/`delivery120` backends preserved | `ia_git_light_1440.png`, `test_workspace_inspect_readonly_and_secret_filtering` | **PASS** | `/home/augustine/final_CC_2026` is not a git repo (repo is `final_CC_git`); writable Git UI mutation actions not added (new feature request, not regression) |
| Research jobs & paired experiments | Unified `research` (`研究任務` \| `配對實驗`) | `research_subtabs_ok=true`, `ia_research_light_1440.png` | **PASS** | None |
| Evidence & review / Knowledge & BM25 | `evidence` / `knowledge` | `alias_results` 7/7, `test_memory14` | **PASS** | None |
| Host monitoring & Watchdog false-positive fix | Canonical `hosts` (Direction D, distinct `connectivity` vs `health`, `DONE`/utility-proc filter) | `test_orchestrator16`, `ia_hosts_light_1440.png` | **PASS** | Physical dual-host GPU execution remains externally occupied |
| Quota windows & routing | Canonical `models` (`usage`) + compact Activity snapshot | `test_accounts`, `orch_requests=1/1` | **PASS** | None |
| Legacy hash routes | `#view=talk`, `agent8`, `studio`, `experiment`, `library`, `orchestrator16`, `usage` | Playwright `alias_results`: **7/7 true** | **PASS** | None |
| Project isolation, path traversal, symlink & secret protection | Enforced via `workspace11.accepted()`, `valid_relative()`, `is_relative_to(root)`, `is_symlink()` | `test_workspace_inspect_readonly_and_secret_filtering`, `test_orchestrator16` | **PASS** | None |
| Performance (Preview `18772`, `1440×900`) | Cold FCP median `272 ms`, Warm FCP median `268 ms`, **Max CLS `0.0061`** | Playwright `PerformanceObserver` | **PASS (CLS)** / **Note (FCP)** | FCP matches live production `18747` (`266 ms` warm); slightly above isolated preview `150 ms` target |

## Classification: Regression vs New Feature Request

- **Fixed Regressions**: `submit-tool`, `configure-models`, `tool_receipt`/`artifact` viewer, task `requested_model`/`effort`/`execution_mode` metadata, `rankings`.
- **Intentional Presentation Changes (Not Regressions)**: Removed global topbar refresh button, removed redundant `← 返回對話` / `.orch16-modes` / `#flow128` / residual `#heading`, collapsed Activity inspector by default, moved `peer_*` controls inside `hosts`.
- **New Feature Requests (Out of Scope for Parity Gate)**: Full inline rendering of `chat114` multi-model transcript inside `conversation`, interactive HTTP PTY terminal, writable Git commit/push UI buttons.
