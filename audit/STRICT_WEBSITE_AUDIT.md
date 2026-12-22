# DuoAI v19.2 — Strict Website Audit Index

- **Baseline**: `release/v19.2-rc @ 798984a` (runtime code `1791615`)
- **Production URL**: `http://127.0.0.1:18747/?runtime19=1`
- **Isolated Preview URL**: `http://127.0.0.1:18765/?runtime19=1`
- **Audit Branch**: `audit/v19.2-strict-website-audit`
- **Reproducible Script**: [run_audit.py](run_audit.py)
- **Raw Data**: [measurements.json](measurements.json)
- **Cold Trace**: [prod_cold_nav_trace.json](traces/prod_cold_nav_trace.json)

## Deliverable Map

1. [EXECUTIVE_SUMMARY.md](EXECUTIVE_SUMMARY.md) — Verdict (`CONDITIONAL PASS`), baseline, top 3 recommendations, strengths, limitations.
2. [PERFORMANCE_BASELINE.md](PERFORMANCE_BASELINE.md) — Cold/warm navigation (n=12 each), API latency (n=12–20), payload, compression, memory growth.
3. [UX_HEURISTIC_REVIEW.md](UX_HEURISTIC_REVIEW.md) — 3-panel architecture, visual hierarchy, screenshots across 3 viewports, accessibility & keyboard audit.
4. [FUNCTIONAL_COVERAGE_MATRIX.md](FUNCTIONAL_COVERAGE_MATRIX.md) — `Feature | Test Case | Expected | Actual | Evidence | Status` matrix.
5. [RESOURCE_EFFICIENCY_REPORT.md](RESOURCE_EFFICIENCY_REPORT.md) — Server RAM/CPU/DB, polling timers, duplicate requests, cache/gzip effectiveness.
6. [DEFECT_REGISTER.md](DEFECT_REGISTER.md) — Evidence-based P0–P4 defects with reproduction, root cause, cost, benefit, and acceptance criteria.
7. [UX_OPTIMIZATION_ROADMAP.md](UX_OPTIMIZATION_ROADMAP.md) — Fix now / Optimize next / Retain or defer, plus explicit "do not change" list.

## Operational Safety

- Production (`18747`) was accessed strictly read-only with low-impact sequential requests.
- Zero production restarts, zero DB mutations, zero GPU jobs, zero external training interference.
