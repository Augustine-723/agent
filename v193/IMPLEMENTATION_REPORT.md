# Implementation Report — DuoAI v19.3

- **Branch**: `develop/v19.3` (worktree `~/DuoAI-v19.3`, based on `audit/v19.2-strict-website-audit @ a8d304f`)
- **Isolated Preview**: `http://127.0.0.1:18766/?runtime19=1` (`duo193-preview.service`)
- **Production Impact**: None (`duo-engine.service` on `18747` untouched)

## Changes Applied (Zero New Architecture, Zero Schema Changes)

| File | Defect / Goal | Summary |
| --- | --- | --- |
| `engine/ui114.css` | DEF-01 (P2) | Changed `html.zen15 #compose` from `position: sticky; bottom: 14px` to `position: relative; margin: 16px 0 0`, preventing overlap over long answers. |
| `engine/ui19.js` | DEF-02, DEF-03, DEF-05, DEF-06, DEF-07 | Scoped checkbox `width: auto` + inline flex labels; widened `modelSel` (`min-width: 14rem; flex: 2 1 14rem`); mapped `o/g/c → Codex/Gemini/Claude` + freshness timestamp; hid redundant header `Agent Runtime` button when active; added conditional auto-poll (4s when tasks are `QUEUED`/`DISPATCHED`/`RUNNING`, stopped when idle/hidden/closed, exponential backoff on errors). |
| `engine/ui114.js` | DEF-05 (P2) | Suspended legacy `refresh114()` polling when `main[data-runtime19]='true'`. |
| `engine/orchestrator16.py` | DEF-04 (P2) | Added thread-safe `15s` TTL cache + single-flight request coalescing (`_cached_ui_call`) for `quota_status()` and `dashboard()`, invalidated on mutations (`acquire_lock`, `release_lock`, peer actions). Decision callers (`route_task`, `dispatch17.tick`) explicitly pass `force=True` so stale quota is never authoritative. |
| `engine/dispatch17.py` | P2 safety | Updated `tick()` to call `orch.quota_status(force=True)`. |
| `engine/Duo.py` | DEF-08 (P3) | Enabled negotiated `gzip` compression (`compresslevel=5`) in `Handler.send()` for JSON responses `> 1024` bytes, setting `Content-Encoding: gzip` + `Vary: Accept-Encoding` while preserving `Cache-Control: no-store` and `X-Frame-Options: DENY`. |
| `engine/runtime19.py` | P5 `revoke-tool` | Added local-CLI-only `revoke_tool(project_id, tool_id)` (HTTP API rejects both `grant-tool` and `revoke-tool`); surfaced `cached` / `cached_at` in `workspace().model_control.quota`. |
| `engine/test_v193_hardening.py` | P2/P5/P8 | Added automated tests for cache coalescing/invalidation/`force=True`, `revoke-tool` 3-gate blocking, and mock dual-host GPU orchestration + checkpoint recovery. |
