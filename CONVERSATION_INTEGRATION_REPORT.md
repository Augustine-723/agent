# Conversation Integration Report

## Unified Experience

- **`conversation` (`對話`)** is now the single canonical conversation destination inside `.dw-shell`.
- Removed the duplicate top-level `討論與檔案` (`talk`) landing item from the left rail.
- Integrated a **discussion-thread switcher** (`<select aria-label="切換既有討論串">`) powered directly by the existing `chat114` `topics` API — **no second conversation store** was created.
- Added direct contextual shortcuts (`檔案預覽` → `files`, `多模型歷史` → existing `#talk` archive for historical transcripts) without duplicating top-level navigation.

## Authorization & Read-Only Safety

- Read-only projects (`mode === 'read_only'`, e.g. `final_CC_2026 · owner: antigravity`) display a single clear notice inside `conversation` and keep all mutation/task-submission controls disabled.
- Project identity and permission (`read_only · owner: antigravity`) appear once in `.dw-topbar`.
- Legacy `#talk` remains accessible as a backward-compatible alias (`#view=talk` → `conversation`) and historical archive shortcut; no endpoint bypasses `runtime19` project authorization.

## Known Honest Limitations

- Full inline rendering of legacy `chat114` discussion messages directly inside `.dw-thread` (without clicking `多模型歷史`) is deferred to avoid mutating `chat114`'s existing state/streaming contract during IA consolidation.
- Interactive multi-turn file upload inside `read_only` projects remains intentionally disabled.
