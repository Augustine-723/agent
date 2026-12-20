# DESIGN.md — DuoAI Design System Principles

## Why the Current UI Feels Poor (Honest Critique of `1930331`)
1. **Triple-nested rounded card soup**: `<section id="runtime19View">` → outer bordered box → `.dw-panel` rounded bordered box → `.dw-panel article` / `<details>` / buttons all sharing identical `1px` borders and `8–12px` radii. Everything competes at the same visual volume.
2. **Flat typographic hierarchy**: almost everything is `13–15px` system sans inside bordered buttons; navigation items, project buttons, action buttons, and badges lack clear weight, tone, and rhythm differentiation.
3. **Excessive chrome & whitespace padding**: big vertical gaps inside the topbar, left rail, and center box reduce usable reading/coding space and make the workspace feel like a form prototype instead of a daily tool.
4. **Weak product identity**: looks like assembled utility widgets rather than a calm, opinionated instrument (unlike Linear's crisp hairlines or ChatGPT's quiet borderless reading canvas).

## Foundational Rules
- **Surfaces over boxes**: separate regions with subtle tonal shifts (`--bg-canvas`, `--bg-sidebar`, `--bg-surface`) and single-edge `1px` hairline dividers (`border-right`, `border-left`, `border-bottom`) — **never** wrap every column in 4-sided rounded boxes.
- **One primary accent**: reserve accent color (`--accent`) strictly for primary submit action, active focus ring, and active indicator — not every badge or button.
- **Restrained typography**: clean UI grotesque + monospace for IDs/models/logs with `font-variant-numeric: tabular-nums`. Use size + muted ink + weight for hierarchy instead of boxes.
- **Quiet metadata**: show `read_only`, `model`, and `quota` as crisp inline status text or tiny status dots — not rows of pill borders.
- **Consistent 4px spacing grid**: compact densities tuned for daily desktop/laptop operation, relaxing cleanly on touch mobile viewports.
