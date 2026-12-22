# Runtime Acceptance Report — DuoAI v19.3

## Scope
Isolated validation of previously `BLOCKED` capabilities without disturbing production `18747`, `final_cc_2026`, or active GPU workloads.

## 1. CLI Tool Authorization Revocation (`revoke-tool`)
- **Status**: **`PASS`** (implemented in `engine/runtime19.py` as local-CLI-only `revoke_tool()`)
- **Verified in `engine/test_v193_hardening.py`**:
  - HTTP API rejects both `grant-tool` and `revoke-tool` (`ValueError`).
  - Local CLI `revoke_tool()` is idempotent and emits `tool_revoke` audit event.
  - Gate 1 (`submit_tool`): rejected immediately.
  - Gate 2 (`dispatch17._take()`): queued task rejected and transitioned to `FAILED` (`tool authority changed`).
  - Gate 3 (`tool_runtime191.execute()`): revoked between claim and execute → returns `tool validation or authorization failed`.

## 2. Dual-Host GPU Orchestration
- **Mock-Worker / Isolated Logic Status**: **`PASS`**
  - Verified in `engine/test_v193_hardening.py::test_dual_host_gpu_mock_orchestration_and_recovery`:
    - Host A `external_busy=True` blocks claim cleanly.
    - Host B `external_busy=False` acquires exclusive `gpu0` lease.
    - Duplicate enqueue returns identical task ID (fingerprint deduplication).
    - Worker heartbeat timeout transitions task to `reconciling`.
    - Recovery with fresh session ID (`sb-2`) and verified SHA-256 checkpoint completes cleanly.
    - Expected offline transition succeeds only when zero active leases remain.
- **Physical Dual-Host GPU Execution Status**: **`BLOCKED`** (Host A RTX 2060 SUPER externally occupied; deferred until idle window — never reported as PASS).
