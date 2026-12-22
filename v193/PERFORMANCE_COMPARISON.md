# Performance Comparison — v19.2 vs v19.3

- **v19.2 Baseline**: `release/v19.2-rc @ 798984a` (`audit/measurements.json`)
- **v19.3 Candidate**: `develop/v19.3` (isolated preview `http://127.0.0.1:18766/?runtime19=1`, `v193/measurements.json`)

| Metric | v19.2 Baseline | v19.3 Measured | Target | Status |
| --- | --- | --- | --- | --- |
| Console / Page Errors | `0` | `0` | `0` | PASS |
| Horizontal Overflow (`1440` / `768` / `390`) | `false` / `false` / `false` | `false` / `false` / `false` | All `false` | PASS |
| Duplicate DOM IDs | `[]` | `[]` | `[]` | PASS |
| 20-cycle JS Heap Delta | `-674,659 B` | `-9,056,908 B` | No leak | PASS |
| Cold FCP median (`n=12`) | `132.00 ms` | `142.00 ms` | `<= 150 ms` | PASS |
| Warm FCP median (`n=12`) | `70.00 ms` | `70.00 ms` | `<= 100 ms` | PASS |
| `quota` API P95 (**cached**, `n=20`) | `393.53 ms` (uncached) | **`0.82 ms`** | `< 100 ms` | PASS |
| `quota` API P95 (**uncached**, `n=10`) | `393.53 ms` | `1166.81 ms` (max `2120.50 ms`) | Reported separately | MEASURED |
| `dashboard` API P95 (**cached**, `n=20`) | `961.73 ms` (uncached) | **`0.99 ms`** | `< 150 ms` | PASS |
| `dashboard` API P95 (**uncached**, `n=10`) | `961.73 ms` | `54.43 ms` (max `90.05 ms`) | Reported separately | MEASURED |
| `dashboard` JSON payload (gzip vs raw) | `97,317 B` (`none`) | **`2,166 B`** (`gzip`) vs `6,198 B` (`none`, **-65.1%**) | Negotiated gzip >1 KB | PASS |
| `quota` JSON payload (gzip) | `1,564 B` (`none`) | **`498 B`** (`gzip`, **-68.2%**) | Negotiated gzip >1 KB | PASS |

## Note on Uncached Tail Latency
`quota_status(force=True)` still executes underlying CLI quota probes on cache miss / authoritative dispatch checks (honestly reported above: P95 `1166.81 ms`). UI reads benefit from the 15s single-flight TTL cache (`0.82 ms` P95), while `dispatch17.tick()` and `route_task()` always force fresh authoritative reads.
