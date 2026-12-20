# UI Component Inventory — DuoAI Unified Workspace

| Component | Source | Reuse / Status |
| --- | --- | --- |
| Unified Shell & Topbar | `engine/ui19.js` (`.dw-shell`, `.dw-topbar`) | Updated — single shell entry point (`工作區`) |
| Persistent Left Nav Rail | `engine/ui19.js` (`.dw-rail`) | New UI wrapper routing into existing `window.goTab()` |
| Project Switcher & Create Form | `engine/ui19.js` + `/runtime19` | Reused unchanged API |
| Conversation Composer & Model Control | `engine/ui19.js` + `/runtime19` | Reused v19.3 controls (readable model selector, aligned checkboxes) |
| Collapsible Activity Panel | `engine/ui19.js` (`.dw-activity`) | Upgraded with collapse toggle (`收合活動` / `展開活動`) |
| Tool Submission & Receipt Viewer | `engine/ui19.js` + `/runtime19` | Reused unchanged |
| Legacy Talk / Files | `engine/ui114.js` (`goTab('talk')`) | Reused unchanged (backward-compatible) |
| Engineering / Terminal / Git | `engine/agent9.py` / `goTab('agent8')` | Reused unchanged |
| Research / Evidence / Resources / Usage | `goTab('studio'\|'evidence'\|'orchestrator16'\|'usage')` | Reused unchanged |
| Theme Tokens (Light / Dark) | `engine/ui114.css` (`--paper`, `--page`, etc.) | Reused automatically |
