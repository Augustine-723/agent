# UX Acceptance Report — Complete Unified Application Shell

## Application-Shell Integration Verdict: **`PASS`**

- **Branch**: `feat/unified-workspace-ui`（基於 `develop/v19.3 @ 5d459cb`）
- **Isolated Preview**: `http://127.0.0.1:18767/?runtime19=1`（`duo-unified-ui-preview.service`）
- **Production Safety**: `duo-engine.service`（`18747`）維持 `release/v19.2-rc @ 798984a` 未變更。

## Architecture Delivered
- **Single persistent `.dw-shell`** created once at startup (global topbar + persistent left rail `.dw-rail` + dynamic central outlet `.dw-outlet` + collapsible right Activity panel `.dw-activity`).
- **Zero iframes, zero cloning, zero duplicate DOM IDs, zero lost listeners**: the real existing `.workspace` DOM node and `#orchestrator16View` are mounted directly inside `.dw-legacy-outlet`.
- **Browser history & reload persistence**: `#view=<id>` synced with `history.pushState` / `popstate` — `history_ok: true`, `reload_preserves_view_in_shell: true`.

## Bugs Caught & Fixed During Real Browser Review
1. `<aside class="dw-activity">` inherited legacy `zen15 aside` off-screen drawer CSS → changed to `<section class="dw-activity">`.
2. `initOrchestrator16()` appended `#orchestrator16View` to `<main>` instead of `.workspace` → updated `engine/ui114.js:439` to mount inside `.dw-legacy-outlet .workspace || .layout .workspace || main` (`ORCH16_INSIDE_SHELL: True`).
3. Mobile nav pills and project buttons shared one row → fixed `≤760px` wrap rules.

## Evidence
- Machine-readable results: [shell_acceptance.json](unified_ui/shell_acceptance.json)
- Screenshots inside `.dw-shell`:
  - [unified_desktop_1440x900.png](unified_ui/screenshots/unified_desktop_1440x900.png)
  - [shell_talk_1440x900.png](unified_ui/screenshots/shell_talk_1440x900.png)
  - [shell_agent8_1440x900.png](unified_ui/screenshots/shell_agent8_1440x900.png)
  - [shell_orchestrator16_1440x900.png](unified_ui/screenshots/shell_orchestrator16_1440x900.png)
  - [shell_studio_1440x900.png](unified_ui/screenshots/shell_studio_1440x900.png)
  - [shell_evidence_1440x900.png](unified_ui/screenshots/shell_evidence_1440x900.png)
  - [shell_usage_1440x900.png](unified_ui/screenshots/shell_usage_1440x900.png)
  - [unified_mobile_390x844.png](unified_ui/screenshots/unified_mobile_390x844.png)
