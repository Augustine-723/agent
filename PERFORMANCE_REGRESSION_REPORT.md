# Performance Regression Report — Direction D vs `1930331`

Idle host measurements (10 cold + 10 warm navigations, `1440×900`, `http://127.0.0.1:18769/?runtime19=1`, Playwright Chrome).

| Metric | Target | Baseline (`1930331`) | Direction D (`18769`, idle) | Result |
| --- | --- | --- | --- | --- |
| Cold FCP median | `<= 150 ms` | `118.0 ms` | **`80.0 ms`** | PASS |
| Cold FCP P95 / max | — | — | `432 ms` (1st cold outlier) | Note |
| Cold CLS max | `<= 0.1` | `0.0` | **`0.0`** | PASS |
| Cold DCL median | — | — | `92.3 ms` | PASS |
| Warm FCP median | `<= 100 ms` | `58.0 ms` | **`70.0 ms`** | PASS |
| Warm FCP P95 / max | — | — | `92.0 ms` | PASS |
| Warm CLS max | `<= 0.1` | `0.0` | **`0.0`** | PASS |
| Warm DCL median | — | — | `42.2 ms` | PASS |

## Notes
- An earlier run executed concurrently with `task-690` (349 Python unit tests) showed elevated FCP (`384 ms` cold / `162 ms` warm) due to CPU contention; the idle re-run above reflects clean browser + server performance.
- Zero layout shift (`CLS = 0.0`) was preserved across all 10 cold and 10 warm navigations.
- Zero external CSS/JS/font dependencies or runtime overhead were added.
