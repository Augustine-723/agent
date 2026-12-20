# Resource Efficiency & Reliability Report — DuoAI v19.2

## 1. Production Resource Footprint (Read-Only Snapshot)
- `duo-engine.service` PID: `1567789` (`active`)
- Current RAM: **`58,093,568 B` (~55.4 MiB)**｜Peak RAM: **`241,827,840 B` (~230.6 MiB)**
- Cumulative CPU: `18.37s`
- Production SQLite DB (`studio.sqlite`): **`24,567,808 B` (~23.4 MiB)**

## 2. Polling & Background Work Audit
- **`engine/ui114.js:223`**: `poll114 = setTimeout(cycle, busyChat114() ? 850 : 3500)`. Properly pauses when `document.hidden`, **but does NOT pause when `main[data-runtime19]` is open**, causing unnecessary background polling while using Runtime19.
- **`engine/ui114.js:1176`**: `checkHealth(false)` runs every `30s` and properly guards on `!document.hidden`.
- **`engine/ui19.js`**: **No automatic polling** when tasks are `QUEUED` or `RUNNING` (users must manually click `重新整理`).

## 3. Requests & Compression
- Cold page load makes **`13` HTTP requests** (`1` HTML + `2` KaTeX assets + `10` JSON POSTs). All legacy tabs (`/studio`, `/personal`, `/workspace11`, `/agent9` ×3, `/takeover12`, `/chat114` ×2) fire eagerly even when `?runtime19=1` is opened.
- HTML uses pre-compressed `PAGE_GZIP` (`99.3 KB` vs `320.4 KB`, **69% savings**).
- JSON API responses send **`Content-Encoding: none`**. Largest measured payload is `POST /orchestrator16` (`dashboard`): **`97,317 B`** uncompressed.

## 4. Caching & Memory
- `runtime19.discover_models()` caches `agy models` results for `300s` (prevents repeated CLI subprocess spawns).
- 20-cycle repeated navigation test on isolated preview showed **`-674,659 B`** net JS heap delta (`3.47 MB → 2.80 MB`, max `11.54 MB` pre-GC). No memory leak detected.

## 5. Reliability & Deduplication
- `scheduler15.run_one()` uses `BEGIN IMMEDIATE` + `UNIQUE(schedule_id, slot)`.
- `research-watchdog` defaults to `dispatch=False` (`scheduler15.py:408`).
- `dispatch17` enforces `UNIQUE(project_id, idempotency_key)` + active unique indexes on project and agent.
- `studio.sqlite` passes `PRAGMA integrity_check = ok` and `foreign_key_check = 0`.
