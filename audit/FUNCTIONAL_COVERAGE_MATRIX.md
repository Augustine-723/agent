# Functional Coverage Matrix — DuoAI v19.2

| Feature | Test Case | Expected | Actual | Evidence | Status |
| --- | --- | --- | --- | --- | --- |
| Project creation & selection | Create `AUTONOMOUS` project, switch project | Persists & selects cleanly | Verified on isolated preview & unit tests | `test_runtime19.py`, `iso_writable_1440x900.png` | PASS |
| Read-only project isolation | View `final_cc_2026` & POST `submit`/`configure-models` | UI shows reason; backend rejects 400 | UI notice shown; backend rejected both | `prod_desktop_1440x900.png`, deploy receipt | PASS |
| Conversation & task persistence | Submit task, complete, reload page | Same task & result recovered | Recovered cleanly across reload | `WORKSPACE_USABILITY_AUDIT.md`, `after_writable.png` | PASS |
| Model discovery | `POST /runtime19 {"action":"workspace"}` | Real `agy`/`claude` models, no fake `codex` list | `agy=17`, `claude=6`, `codex=[]` with note | `deploy_receipt`, `MODEL_CONTROL_AUDIT.md` | PASS |
| Reasoning effort & overrides | Project default + per-task override | Task inherits or overrides correctly | Passed all assertions | `test_model_control.py` (6/6) | PASS |
| Provider disable enforcement | Disable `codex`, submit `agent='codex'` | Rejected server-side | `ValueError` raised | `test_model_control.py` | PASS |
| CLI argument propagation | Build flags for `codex`/`agy`/`claude` | Exact `--model` / `--effort` / `-c` flags | Matched expected vectors | `test_model_control.py` | PASS |
| Verified execution model | Parse JSON with & without `model` field | Never fabricate when absent | Returned `None` when absent; exact ID when present | `test_model_control.py` | PASS |
| Single vs adaptive routing | Exhaust quota / unavailable agent | `single` stays strict; `adaptive` falls back | Passed deterministic fixtures | `test_model_control.py`, `test_readiness192.py` | PASS |
| Independent peer review | v18.1/v19.2 multi-model review receipts | Saved independent turns & evidence adjudication | Verified in prior baseline receipts | `acceptance/duo192_runtime_receipts.json` | PASS |
| Tool runtime & revocation | Native/CLI/MCP/API + revoke config | Revoke blocks submit/claim/execute | All 3 gates blocked immediately | `test_tool_runtime191.py`, dry-run receipt | PASS |
| Task pause/resume/cancel | Control `QUEUED`/`PAUSED`/`RUNNING` tasks | State transitions fenced cleanly | Passed | `test_runtime19.py`, `test_tool_runtime191.py` | PASS |
| Restart recovery & DB integrity | v14.0→v19.2 cutover & hotfix restarts | `integrity_check=ok`, FK `0`, 0 data loss | 43 original tables 0 mismatches | `duo192_prod_cutover_receipt.json` | PASS |
| Duplicate-dispatch protection | Scheduler slot uniqueness & watchdog | `UNIQUE(schedule_id,slot)`, `dispatch=False` | Live logs confirm 0 dispatches on `log_stalled` | `PRODUCTION_HANDOVER.md` | PASS |
| Legacy Talk & Quota endpoints | `POST /chat114 (topics)`, `POST /orchestrator16 (quota)` | HTTP 200 | HTTP 200, 0 errors | `measurements.json` | PASS |
| Legacy Talk visual layout | Render long answer with composer | No overlap | Floating composer overlaps text | `prod_legacy_1440x900.png` | FAIL |
| Model Control checkbox / select UX | Open expanded settings & mobile width | Clean checkbox spacing, readable model ID | Wide checkbox gap, truncated `Gemini Hyd...` | `iso_adv_open_1440x900.png`, `iso_mobile_390x844.png` | FAIL |
| Dual-host physical GPU dispatch | Run on Host A + Host B | Lease & train cleanly | Deferred due to external Host A GPU occupancy | `RELEASE_BLOCKERS.md` | BLOCKED |
| Revoke-tool CLI subcommand | Run CLI revoke command | Symmetric to `grant-tool` | Not implemented (config revoke works) | `AUTHORIZATION_REVIEW.md` | BLOCKED |
| LAN / Tailscale WAN throttling | Multi-profile network benchmark | Measured WAN percentiles | Loopback-only in this audit | `PERFORMANCE_BASELINE.md` | NOT APPLICABLE |

## Coverage Summary
- **PASS**: `15`
- **FAIL**: `2` (both `P2` UI/layout defects, zero security/data loss)
- **BLOCKED**: `2` (GPU occupancy + missing `revoke-tool` CLI)
- **NOT APPLICABLE**: `1` (LAN/Tailscale throttling)
