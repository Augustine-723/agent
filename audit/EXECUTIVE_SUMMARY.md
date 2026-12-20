# DuoAI v19.2 — Executive Summary (Strict Website Audit)

## Final Verdict: **`CONDITIONAL PASS`**

DuoAI v19.2 (`release/v19.2-rc @ 798984a`, runtime `1791615`) is **fast, stable, zero-error, and secure enough for daily autonomous-agent dogfooding**, with a few real, measured UX and tail-latency issues worth addressing in the next maintenance sprint. No **P0** or **P1** defects were found in the primary `Agent Runtime` (`?runtime19=1`) workflow.

## 1. Key Measured Baseline (`http://127.0.0.1:18747/?runtime19=1`)

| Metric | Cold (`n=12`) | Warm (`n=12`) |
| --- | --- | --- |
| TTFB median / P95 | `2.90 ms` / `7.51 ms` | `3.40 ms` / `5.19 ms` |
| FCP median / P95 | `132.00 ms` / `183.60 ms` | `70.00 ms` / `99.40 ms` |
| Load median / P95 | `115.10 ms` / `162.18 ms` | `67.95 ms` / `97.90 ms` |
| Transferred / Decoded HTML | `99,603 B` (gzip) / `320,411 B` | `99,603 B` / `320,411 B` |
| Console / Page Errors | `0` / `0` | `0` / `0` |
| 20-cycle JS Heap Delta (isolated) | — | `-674,659 B` (no leak) |
| Server Footprint (`duo-engine.service`) | RAM `58.1 MB` (peak `241.8 MB`) | DB `24.6 MB` |

## 2. Three Highest-Impact Recommendations

1. **Fix legacy Talk composer overlap & Model Control checkbox/select layout (`P2`)**: In `prod_legacy_1440x900.png`, the floating composer overlaps conversation text; in `iso_adv_open_1440x900.png`, provider checkboxes have huge horizontal gaps and model dropdowns truncate (`Gemini Hyd...`).
2. **Cache/isolate expensive `orchestrator16` polling & skip background legacy polls inside Runtime19 (`P2`)**: `POST /orchestrator16` (`quota`) hit **P95 `393.53 ms` / max `872.81 ms`**; `dashboard` hit **P95 `961.73 ms` / max `2117.64 ms`** (`97.3 KB` uncompressed JSON). Also `ui114.js` polls every `3.5s` even when `data-runtime19` is active, while `ui19.js` lacks auto-polling for `QUEUED`/`RUNNING` tasks.
3. **Humanize quota labels, hide redundant header button, & add gzip for JSON APIs (`P3`)**: Replace raw `o/g/c` keys with `Codex/Gemini/Claude`, hide duplicate `Agent Runtime` button when already inside Runtime19, and optionally gzip JSON API responses > 1 KB.

## 3. Strengths Worth Retaining

- **Pre-compressed `PAGE_GZIP` + `ETag` + `X-Frame-Options: DENY`** in `engine/Duo.py` (~69% HTML size reduction, zero per-request CPU cost).
- **Zero console/page errors** across all 24 production navigations and 20 isolated reload cycles.
- **Zero horizontal overflow** across `1440×900`, `768×1024`, and `390×844` viewports, and zero duplicate DOM IDs.
- **Honest security & state semantics**: `final_cc_2026` stays `read_only` / `antigravity` server-side; `verified_model` is never fabricated; `studio.sqlite` integrity is `ok`.

## 4. Remaining Limitations

- Small sample count (`n=12` for cold/warm nav and `quota`/`dashboard`; `n=20` for fast GET/chat APIs) — P95 values reflect single-host loopback conditions, not LAN/Tailscale WAN variability.
- Dual-host physical GPU execution remains `BLOCKED` (external GPU occupancy on Host A).
- Production mutations were NOT performed; write/restart tests used isolated previews and unit/integration suites.
