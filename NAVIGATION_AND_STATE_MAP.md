# Navigation and State Map

## Canonical Routes & Backward-Compatible Aliases

| Hash Route | Canonical View | Mount Target |
| --- | --- | --- |
| `#view=conversation` (default) | `conversation` | `.dw-conversation` |
| `#view=talk` (alias) | `conversation` | `.dw-conversation` |
| `#view=files` | `files` | `.dw-sem-view` |
| `#view=terminal` | `terminal` | `.dw-sem-view` |
| `#view=agent8` (alias) | `terminal` | `.dw-sem-view` |
| `#view=git` | `git` | `.dw-sem-view` |
| `#view=research` | `research` | `.dw-legacy-outlet` (`#studio` / `#experiment`) |
| `#view=studio` (alias) | `research` (`studio` sub-tab) | `.dw-legacy-outlet` |
| `#view=experiment` (alias) | `research` (`experiment` sub-tab) | `.dw-legacy-outlet` |
| `#view=evidence` | `evidence` | `.dw-legacy-outlet` (`#evidence`) |
| `#view=knowledge` | `knowledge` | `.dw-legacy-outlet` (`#library`) |
| `#view=library` (alias) | `knowledge` | `.dw-legacy-outlet` |
| `#view=hosts` | `hosts` | `.dw-legacy-outlet` (`#orchestrator16View`) |
| `#view=orchestrator16` (alias) | `hosts` | `.dw-legacy-outlet` |
| `#view=models` | `models` | `.dw-legacy-outlet` (`#usage`) |
| `#view=usage` (alias) | `models` | `.dw-legacy-outlet` |
| `#view=settings` | `settings` | `.dw-sem-view` |

## Persistent State Boundaries

- **Existing SQLite (`studio.sqlite`)**: zero schema changes, zero second database.
- **Activity Inspector state**: `localStorage['duo.activity.open']` (defaults to collapsed `'0'`).
- **Polling discipline**:
  - `conversation`: polls `/runtime19` every 4s (backoff on error) **only** when active task exists and tab is visible.
  - `hosts`: zero background `setInterval`; fetches once on open and on explicit `立即巡檢` / `重新整理` click.
  - `files` / `terminal` / `git` / `settings`: fetch on view open / project switch only.
