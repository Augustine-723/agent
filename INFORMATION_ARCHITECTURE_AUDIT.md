# Information Architecture Audit

- **Production Baseline**: `release/v19.2-rc @ 9ef1e89`
- **Implementation Branch**: `refactor/ia-semantic-workspace` (stacked on `fix/direction-d-semantic-ui @ ae97411`)
- **Isolated Preview**: `http://127.0.0.1:18772/?runtime19=1` (production `18747` untouched)

## Key Architectural Defects Found in `9ef1e89`

1. **Mislabeled legacy wrappers**: Left rail labeled `agent8` as `Terminal 與 Git`, even though `#agent8` in `engine/Duo.py` is actually `研究導航` (an 11-stage research plan wizard with no terminal or Git UI).
2. **Duplicate conversation interfaces**: `conversation` (`runtime19`) and `talk` (`chat114` + `#flow128`) acted as competing top-level conversation pages.
3. **Fragmented research pages**: `studio` (`研究任務`) and `experiment` (`配對實驗`) split tightly coupled research execution and paired metrics into separate top-level items.
4. **Missing real Workspace tools**: No dedicated `檔案` (Files), `終端機` (Terminal), `Git`, or `設定` (Settings) views existed in `.dw-shell`.
5. **Global chrome bloat**:
   - Redundant global browser refresh button (`重整`) in `.dw-topbar`.
   - Redundant `← 返回對話` buttons (`.zen-back-btn15`), internal `.orch16-modes` strip, `#flow128` strip, and residual `#heading` (`研究筆記 4`) across mounted views.
   - Repeated project ownership/authorization labels across topbar, conversation header, and right inspector `Authority` list.
6. **Permanent empty Activity column**: `.dw-activity` defaulted to open (`17.75rem`), reserving empty horizontal space even when idle.

## Structural Resolution

- Consolidated to **10 canonical semantic views** across 3 groups:
  - **工作區**: `對話` · `檔案` · `終端機` · `Git`
  - **研究**: `研究與實驗` · `證據與審查` · `知識與記憶`
  - **系統**: `主機與資源` · `模型與額度` · `設定`
- Added strictly **read-only, least-privilege** `inspect_project_workspace()` actions (`workspace-files`, `workspace-preview`, `workspace-git`, `workspace-terminal`) reusing `workspace11.accepted()` and `workspace11.valid_relative()` — zero schema changes, zero second database, zero mutation bypass.
- Collapsed Activity inspector by default (`localStorage['duo.activity.open']`).
- Removed global browser refresh button from `.dw-topbar`.
