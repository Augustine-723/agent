# Performance Regression Report — Unified Workspace UI vs v19.3

| Metric | v19.3 Baseline (`5d459cb`) | Unified UI (`feat/unified-workspace-ui`) | Status |
| --- | --- | --- | --- |
| Cold FCP median | `142.0 ms` (`n=12`) | `148.0 ms` (`n=5`) | PASS (`<= 150 ms`) |
| Console errors | `0` | `0` | PASS |
| Duplicate DOM IDs | `[]` | `[]` | PASS |
| Overflow (`1440`/`1280`/`768`/`390`) | `false` | `false` (all 4) | PASS |
| API caching & gzip JSON | Enabled (inherited) | Unchanged (inherited) | PASS |
| Backend regressions | 349 engine (1 skipped) + 35 integration OK | Zero backend edits | PASS |

## Note
Production `18747` remains untouched on `release/v19.2-rc @ 798984a` (per explicit cancellation of pending v19.3 deployment).
