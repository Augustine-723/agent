# UX Acceptance Report — DuoAI Unified Workspace UI

## Status: **`CONDITIONAL PASS`**（統一三欄外殼、左側常駐導覽與右側可收合活動面板已於隔離預覽驗收；切換至舊版分頁仍需透過頂部 `工作區` 按鈕返回）

- **Isolated Preview**: `http://127.0.0.1:18767/?runtime19=1`（`duo-unified-ui-preview.service`）
- **Branch**: `feat/unified-workspace-ui`（基於 `develop/v19.3 @ 5d459cb`）

## Visual Fixes Caught During Browser Review
1. **Right activity panel hidden by legacy `zen15 aside` drawer CSS**: Originally used `<aside class="dw-activity">`, which inherited `transform: translateX(-105%)` from `ui114.css`. Fixed by switching to `<section class="dw-activity">`.
2. **Mobile nav wrapping**: Updated `.dw-rail` / `.dw-proj-list` / `.dw-divider` rules at `≤760px` so nav pills and project buttons wrap cleanly in separate rows.

## Viewport Checks
- Desktop `1440×900`: `overflow_x: false`
- Laptop `1280×720`: `overflow_x: false`
- Tablet `768×1024`: `overflow_x: false`
- Mobile `390×844`: `overflow_x: false`
- Activity panel collapse toggle: `PASS`
- Console errors: `0`
- Duplicate DOM IDs: `[]`

## Screenshots
- [unified_desktop_1440x900.png](unified_ui/screenshots/unified_desktop_1440x900.png)
- [unified_laptop_1280x720.png](unified_ui/screenshots/unified_laptop_1280x720.png)
- [unified_tablet_768x1024.png](unified_ui/screenshots/unified_tablet_768x1024.png)
- [unified_mobile_390x844.png](unified_ui/screenshots/unified_mobile_390x844.png)
- [unified_collapsed_1440x900.png](unified_ui/screenshots/unified_collapsed_1440x900.png)

## Strengths & Trade-offs
- **Strengths**: Zero internal jargon in nav, single-click access to all 7 workspace areas, reusable v19.3 model controls, full backward compatibility with `?runtime19=1` and existing APIs.
- **Trade-off / Remaining Limitation**: Legacy views (`talk`, `agent8`, `studio`, `evidence`, `orchestrator16`, `usage`) still render inside the original DOM container outside `.dw-shell`; users return via the persistent `工作區` top-bar button. Full embedding of legacy DOM panes inside `.dw-shell` is deferred to avoid risky DOM reparenting.
