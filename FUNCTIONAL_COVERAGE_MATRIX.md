# Functional Coverage Matrix — Direction D (`feat/direction-d-workspace`)

| Feature | Test Case | Expected | Actual | Evidence | Status |
| --- | --- | --- | --- | --- | --- |
| Persistent `.dw-shell` | Open all 9 views in Light & Dark | Shell stays mounted | `all_shells_ok: true` (18/18) | `design_acceptance_metrics.json` | PASS |
| Zero duplicate IDs | Scan all `[id]` across 9 views × 2 themes | `0` duplicates | `dup_ids: {}` | `design_acceptance_metrics.json` | PASS |
| Console / Page errors | Navigate all 9 views + favicon | `0` errors | `console_errors: []`, `page_errors: []` | `design_acceptance_metrics.json` | PASS |
| Command Palette (`⌘K`) | Open via `Ctrl+K`, close via `Escape` | Opens & closes cleanly | `cmdk_ok: true` | `design_acceptance_metrics.json` | PASS |
| Hash / reload recovery | Reload `#view=studio` | Restores `studio` inside shell | `reload_view_studio: "studio"` | Playwright check | PASS |
| Project creation | Create `unified-demo` via rail form | Persists in SQLite & loads | Created & rendered in UI | `conversation_dark_1440.png` | PASS |
| Responsive layouts | `1440`, `1280`, `768`, `390`, `390` menu open | Zero horizontal overflow | `overflow_any: false` (22/22) | `design_acceptance_metrics.json` | PASS |
| Engine regression suite | Isolated `HOME`, `unittest discover -s engine` | Match baseline | `Ran 349 tests in 168.493s — OK (skipped=1)` | `task-690` | PASS |
| Integration test suite | Isolated `HOME`, `unittest discover -s tests` | Match baseline | `Ran 35 tests in 15.633s — OK` | `task-716` | PASS |
| Physical dual-host GPU | Host B occupied / deferred | Deferred per policy | Not executed | Policy | BLOCKED (external occupancy) |
