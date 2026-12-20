# Performance Baseline — DuoAI v19.2

- **Environment**: Linux loopback (`127.0.0.1`), Python `3.12.3`, system Google Chrome via Playwright, `duo-engine.service` PID `1567789`.
- **Methodology Note**: Sample counts are `n=12` (cold/warm navigation, `workspace`, `quota`, `dashboard`) and `n=20` (GET HTML, `chat114`). Percentiles are indicative for loopback latency and **do not** represent LAN/Tailscale WAN tail latency. CLI startup and LLM inference latency are excluded.

## 1. Navigation Metrics (`GET /?runtime19=1`)

| Metric | Cold Min | Cold Median | Cold P95 | Cold Max | Warm Median | Warm P95 | Warm Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| TTFB (ms) | `2.00` | `2.90` | `7.51` | `8.50` | `3.40` | `5.19` | `5.30` |
| FCP (ms) | `104.00` | `132.00` | `183.60` | `232.00` | `70.00` | `99.40` | `128.00` |
| DOMContentLoaded (ms) | `90.40` | `105.85` | `153.68` | `205.60` | `57.05` | `89.75` | `117.80` |
| Load (ms) | `96.60` | `115.10` | `162.18` | `213.00` | `67.95` | `97.90` | `124.30` |
| Transfer Size (B) | `99,603` | `99,603` | `99,603` | `99,603` | `99,603` | `99,603` | `99,603` |
| Decoded Size (B) | `320,411` | `320,411` | `320,411` | `320,411` | `320,411` | `320,411` | `320,411` |
| HTTP Requests | `13` | `13` | `14.45` | `15` | `13` | `13.45` | `14` |
| JS Heap Used (B) | `2.39M` | `2.39M` | `2.42M` | `2.44M` | `7.66M` | `12.01M` | `12.23M` |
| Console / Page Errors | `0` | `0` | `0` | `0` | `0` | `0` | `0` |

## 2. API Latency Benchmarks (Read-Only Production)

| Endpoint | `n` | Encoding | Median (ms) | P95 (ms) | Max (ms) | Stdev | Bytes (med) | Errors |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /?runtime19=1` (gzip) | `20` | `gzip` | `0.78` | `2.11` | `22.77` | `4.91` | `99,303` | `0` |
| `GET /?runtime19=1` (raw) | `20` | `none` | `0.84` | `0.99` | `0.99` | `0.06` | `320,411` | `0` |
| `GET /` (gzip) | `20` | `gzip` | `0.78` | `0.97` | `0.99` | `0.07` | `99,303` | `0` |
| `POST /runtime19` (`workspace`) | `12` | `none` | `2.61` | `2.83` | `2.87` | `0.13` | `4,968` | `0` |
| `POST /chat114` (`topics`) | `20` | `none` | `1.90` | `2.20` | `2.29` | `0.12` | `95` | `0` |
| `POST /orchestrator16` (`quota`) | `12` | `none` | `1.19` | **`393.53`** | **`872.81`** | `251.61` | `1,564` | `0` |
| `POST /orchestrator16` (`dashboard`) | `12` | `none` | `15.13` | **`961.73`** | **`2117.64`** | `606.93` | **`97,317`** | `0` |

### Key Bottleneck Evidence
- **HTML delivery is already fast**: `PAGE_GZIP` reduces HTML from `320,411 B` to `99,303 B` (**69.0% reduction**) with sub-millisecond median TTFB.
- **Uncompressed API JSON**: `POST /orchestrator16` (`dashboard`) returns **`97,317 B`** uncompressed even when the client sends `Accept-Encoding: gzip`.
- **Tail-latency spikes in `orchestrator16`**: `quota` and `dashboard` show high variance (`stdev=251.61 ms` and `606.93 ms`) caused by occasional uncached CLI/telemetry probes.

## 3. 20-Cycle Repeated Navigation Memory Check (Isolated Preview `18765`)

- Samples: `20`
- Start JS heap: `3,473,638 B`
- End JS heap: `2,798,979 B`
- Min / Max: `2,790,771 B` / `11,538,638 B`
- Net delta: **`-674,659 B`** (GC reclaims cleanly; no monotonic leak observed).

## 4. Not Tested in This Run
- LAN / Tailscale WAN latency and controlled DevTools throttling (noted as limitation).
- CLS / LCP / INP Web Vitals observers were not emitted during short loopback load without user interaction.
