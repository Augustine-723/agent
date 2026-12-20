# Functional Coverage Matrix — DuoAI v19.3

| Feature | Test Case | Expected | Actual | Evidence | Status |
| --- | --- | --- | --- | --- | --- |
| Project creation & selection | Create/switch `AUTONOMOUS` project | Persists & selects | Verified | `test_runtime19.py`, `v193_desktop_1440x900.png` | PASS |
| Read-only isolation | `final_cc_2026` submit/grant/revoke/configure | Blocked server-side | All blocked with `ValueError` | `test_v193_hardening.py` | PASS |
| Legacy Talk composer (DEF-01) | Static relative layout in `ui114.css` | No overlap over answer text | `position: relative; margin: 16px 0 0` | `engine/ui114.css:521` | PASS |
| Model Control checkboxes & select (DEF-02/03) | Expanded settings at 1440/768/390px | Compact checkboxes, readable model selector | Verified visually | `v193_adv_open_1440x900.png`, `v193_mobile_390x844.png` | PASS |
| Quota labels & freshness (DEF-06) | Render quota summary | Human-readable `Codex`/`Gemini`/`Claude` + cached/live timestamp | Verified visually | `v193_adv_open_1440x900.png` | PASS |
| Duplicate header button (DEF-07) | Open Runtime19 view | Only `原有工作台` shown | Verified visually | `v193_desktop_1440x900.png` | PASS |
| API caching & coalescing (DEF-04) | 5 concurrent requests + mutation invalidation + `force=True` | 1 backend call, 4 cache hits, bypass works | Passed all assertions | `test_v193_hardening.py` | PASS |
| Conditional polling (DEF-05) | Pause `poll114` in Runtime19; auto-poll active tasks only | Stops when idle/hidden/closed | Implemented & reviewed | `engine/ui114.js`, `engine/ui19.js` | PASS |
| Negotiated JSON gzip (DEF-08) | `Accept-Encoding: gzip` on JSON > 1 KB | `Content-Encoding: gzip`, `Vary: Accept-Encoding` | `6198 B → 2166 B` (-65.1%), `498 B` quota | `v193/measurements.json` | PASS |
| CLI `revoke-tool` (P5) | Local CLI revoke, HTTP reject, 3-gate block | Blocks submit/claim/execute | All 3 gates blocked, HTTP rejected | `test_v193_hardening.py` | PASS |
| Dual-host GPU orchestration (mock) | Host A busy, Host B idle, dup prevent, timeout, ckpt recover | Leases Host B, recovers cleanly | Passed all assertions | `test_v193_hardening.py` | PASS |
| Physical dual-host GPU execution | Real GPU run on Host A + Host B | Train on idle hardware | Host A GPU externally occupied | `RUNTIME_ACCEPTANCE_REPORT.md` | BLOCKED |
| Regression suites | 7 engine suites | All pass | **47/47 OK** | `SECURITY_REGRESSION_REPORT.md` | PASS |
