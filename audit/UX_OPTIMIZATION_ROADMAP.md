# UX & Performance Optimization Roadmap — DuoAI v19.2

## 1. Fix Now (Confirmed High-Impact Defects, Small Cost)
1. **DEF-02 & DEF-03 & DEF-06 & DEF-07 (`XS`, `engine/ui19.js` CSS/label polish)**: Fix checkbox stretching, widen model dropdown so full model IDs are readable, map `o/g/c` → `Codex/Gemini/Claude`, and hide duplicate `Agent Runtime` header button while active.
2. **DEF-01 (`S`, legacy Talk CSS)**: Add bottom scroll padding so the floating composer never overlaps the transcript.
3. **DEF-05 (`S`, smart polling)**: Pause legacy `poll114` when `main[data-runtime19]` is open; add lightweight conditional polling in `ui19.js` only when a task is `QUEUED` or `RUNNING`.

## 2. Optimize Next (Measurable Improvements, Reasonable Cost)
1. **DEF-04 (`M`)**: Short TTL cache (15–30s) for `orchestrator16` `quota`/`dashboard` UI reads to eliminate `873ms` / `2118ms` tail spikes.
2. **DEF-08 (`S`)**: Gzip JSON API responses > 1 KB in `Duo.py` (especially `dashboard` at `97.3 KB` raw) to benefit LAN/Tailscale usage.
3. **DEF-09 (`M`)**: Incremental `aria-label` pass on legacy tab controls.

## 3. Retain or Defer (Do Not Change Now)
- **Retain unchanged**:
  - 3-panel `Projects` / `Conversation` / `Activity` layout and responsive CSS grid.
  - Pre-compressed `PAGE_GZIP`, `ETag`, `X-Frame-Options: DENY` in `Duo.py`.
  - Read-only `final_cc_2026` isolation & server-side enforcement in `runtime19.py` / `dispatch17.py`.
  - Honest `verified_model` extraction and non-fabricated `codex` model discovery note.
  - `scheduler15` `UNIQUE(schedule_id, slot)` and `research-watchdog` `dispatch=False` defaults.
- **Defer**:
  - **DEF-10** (lazy-loading legacy init when `?runtime19=1` is opened) — current cold load is already `115ms` median; wait until post-dogfooding.
  - Physical dual-host GPU execution (`FEATURE_BLOCKER` until Host A GPU is idle).
  - Full legacy module pruning / v20 redesign.
