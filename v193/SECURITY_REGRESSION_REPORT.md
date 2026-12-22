# Security & Regression Report — DuoAI v19.3

## 1. Security Checks
- **Production isolation**: `duo-engine.service` (`18747`) untouched throughout development and testing.
- **Read-only project isolation**: `final_cc_2026` remains `read_only` / `antigravity`; `submit`, `configure-models`, `grant-tool`, `submit-tool` all blocked server-side.
- **Tool revocation**: Both `grant-tool` and `revoke-tool` restricted to local CLI; HTTP API rejects both.
- **Quota integrity**: `dispatch17.tick()` and `orchestrator16` decision callers pass `force=True` — **stale cached quota values are never used as authoritative permission to launch tasks**.
- **HTTP security headers**: `Cache-Control: no-store`, `X-Frame-Options: DENY`, and `Vary: Accept-Encoding` preserved when JSON gzip compression is negotiated (> 1 KB).
- **Verified execution model**: `extract_verified_model()` never fabricates model identity.
- **Secrets**: Zero credentials, production DB files, or private conversations committed.

## 2. Targeted Regression Results (Isolated `HOME`)
| Suite | Tests | Result |
| --- | --- | --- |
| `test_v193_hardening.py` | 3 | OK |
| `test_model_control.py` | 6 | OK |
| `test_runtime19.py` | 12 | OK |
| `test_tool_runtime191.py` | 5 | OK |
| `test_readiness192.py` | 3 | OK |
| `test_orchestrator16.py` | 9 | OK |
| `test_research17.py` | 9 | OK |
| **Total** | **47** | **47/47 OK** |
