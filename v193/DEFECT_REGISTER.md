# Defect Register — DuoAI v19.3

| ID | Original Sev | Status in v19.3 | Resolution / Evidence |
| --- | --- | --- | --- |
| DEF-01 | P2 | **FIXED** | `engine/ui114.css:521` changed `#compose` from `position: sticky` to `position: relative; margin: 16px 0 0`. |
| DEF-02 | P2 | **FIXED** | `engine/ui19.js` scoped checkbox `width: auto` + inline flex labels (verified in `v193_adv_open_1440x900.png` & mobile). |
| DEF-03 | P2 | **FIXED** | `engine/ui19.js` widened `modelSel` (`min-width: 14rem; flex: 2 1 14rem`). |
| DEF-04 | P2 | **FIXED** | `engine/orchestrator16.py` added 15s TTL cache + single-flight coalescing + invalidation; cached P95 `quota=0.82ms`, `dashboard=0.99ms`. Authoritative callers pass `force=True`. |
| DEF-05 | P2 | **FIXED** | `ui114.js` pauses `poll114` while Runtime19 is open; `ui19.js` polls conditionally only for active tasks. |
| DEF-06 | P3 | **FIXED** | Mapped `o/g/c → Codex/Gemini/Claude` + freshness timestamp (`cached`/`live`). |
| DEF-07 | P3 | **FIXED** | Hidden redundant header `Agent Runtime` button when `main[data-runtime19]` is set. |
| DEF-08 | P3 | **FIXED** | `Duo.py` negotiates gzip compression for JSON responses > 1 KB (-65.1% to -68.2% payload reduction). |
| DEF-09 | P3 | **OPEN (Non-blocking)** | Hidden legacy DOM unlabeled controls (deferred for gradual legacy maintenance). |
| DEF-10 | P4 | **DEFERRED** | Eager legacy initialization on `?runtime19=1` (cold FCP already `142ms`). |
| GPU-01 | Feature Blocker | **BLOCKED (Physical)** | Mock dual-host GPU orchestration PASS; real physical dual-host run deferred until Host A GPU is idle. |
