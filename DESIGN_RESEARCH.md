# Design Research — DuoAI Workspace

## 1. Root Cause of Current Visual Dissatisfaction (`1930331`)
Inspecting the rendered UI (`unified_desktop_1440x900.png`, `shell_talk_1440x900.png`, `shell_orchestrator16_1440x900.png`) reveals why engineering correctness did not feel like product craft:
1. **Triple-nested rounded card soup**: `<section id="runtime19View">` → outer rounded border → `.dw-panel` rounded border → inner `article`/`details`/buttons all sharing the same `1px` line weight.
2. **Every control looks like a button**: project rows, nav items, and metadata pills compete equally for attention.
3. **Weak typographic hierarchy & rhythm**: lack of deliberate separation between UI sans, prose reading measure, and tabular monospace metadata (`IDs`, `models`, `quotas`).
4. **Wasted vertical/horizontal chrome**: margins between boxed columns shrink usable conversation/code space.

## 2. Reference Product Patterns Studied
| Reference | Pattern Worth Adopting for DuoAI | Pattern That Does NOT Fit DuoAI |
| --- | --- | --- |
| **Linear** | Full-height `1px` hairline split panes, compact `12.5–13px` density, tabular monospace metadata, `⌘K` command bar, crisp status dots | Issue-tracker-only lifecycle wording |
| **ChatGPT / Claude** | Borderless reading canvas (`<= 700px` measure), bottom-docked cohesive composer with embedded model/effort pills, calm left sidebar | Hiding execution telemetry / quota controls too deeply |
| **Cursor** | Docked command/execution bottom bar, clear split between prompt/reasoning and structured diff/status inspector | Full IDE file-tree complexity on non-coding research tasks |
| **Antigravity** | Clear separation of agent planning, execution state, and verifiable artifact receipts; honest permission boundaries | Separate primary app framing that splits chat from engineering |

## 3. Core Design Shift Across All Three Prototypes
- **Surfaces + single-edge hairlines** instead of 4-sided nested card boxes.
- **One restrained accent color** reserved for primary submit and active selection.
- **Quiet tabular monospace** for `session_id`, `model`, `mode`, `quota`, and timestamps.
- **Interactive Light & Dark themes** built on semantic CSS tokens (`duo-design-engineering/tokens.json`).
