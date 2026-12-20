# DESIGN.md — DuoAI Design System Principles

## Why the Current UI Feels Poor (Honest Critique of `1930331`)
1. **Triple-nested rounded card soup**: `<section id="runtime19View">` → outer bordered box → `.dw-panel` rounded bordered box → `.dw-panel article` / `<details>` / buttons all sharing identical `1px` borders and `8–12px` radii. Everything competes at the same visual volume.
2. **Flat typographic hierarchy**: almost everything is `13–15px` system sans inside bordered buttons; navigation items, project buttons, action buttons, and badges lack clear weight, tone, and rhythm differentiation.
3. **Excessive chrome & whitespace padding**: big vertical gaps inside the topbar, left rail, and center box reduce usable reading/coding space and make the workspace feel like a form prototype instead of a daily tool.
4. **Weak product identity**: looks like assembled utility widgets rather than a calm, opinionated instrument (unlike Linear's crisp hairlines or ChatGPT's quiet borderless reading canvas).

## Approved System: Direction D (Hybrid Professional Workspace)
Tokens live in `duo-design-engineering/tokens.json` (`active_direction: "D_hybrid"`).

| Token | Light | Dark (Refined Slate) | Usage |
| --- | --- | --- | --- |
| `--page` / `--d-canvas` | `#fcfcfb` | `#12161d` | Main workspace background |
| `--subtle` / `--d-sidebar` | `#f4f4f1` | `#171c25` | Topbar, left rail, inspector |
| `--paper` / `--d-surface` | `#ffffff` | `#1c222d` | Docked composer, inputs, popovers |
| `--ink` | `#16171a` | `#e7ecf3` | Primary text |
| `--muted` | `#5d636e` | `#94a0b2` | Secondary labels & metadata |
| `--line` | `#e1e3e6` | `#283140` | Single-edge `1px` hairlines |
| `--accent` | `#1e56a0` | `#6ea2ff` | Active nav, primary CTA, focus ring |
| `--tint` | `#eaf0f8` | `#1c2c44` | Active indicator wash |

## Foundational Rules
- **Surfaces over boxes**: separate regions with subtle tonal shifts and single-edge `1px` hairline dividers (`border-right`, `border-left`, `border-bottom`) — **never** wrap every column in 4-sided rounded boxes.
- **One primary accent**: reserve accent color (`--accent`) strictly for primary submit action, active focus ring, and active indicator — not every badge or button.
- **Restrained typography**: clean UI grotesque + monospace for IDs/models/logs with `font-variant-numeric: tabular-nums`. Use serif (`Georgia`, `Noto Serif TC`) **only** for project titles, research findings, and editorial prose headers.
- **Width discipline**: cap `conversation` prose and composer at `720px`; keep Terminal, tables, engineering, and research tools full-width.
- **Quiet metadata**: show `read_only`, `model`, and `quota` as crisp inline status text or tiny status dots paired with text — not rows of pill borders.
- **Accessibility & motion**: visible `:focus-visible` outlines, keyboard command palette (`⌘K`/`Ctrl+K`), expandable mobile nav (no clipped controls at `390px`), and `prefers-reduced-motion: reduce`.
- **Consistent 4px spacing grid**: compact densities tuned for daily desktop/laptop operation, relaxing cleanly on touch mobile viewports.
