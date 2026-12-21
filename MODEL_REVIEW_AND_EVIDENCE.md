# Model Review & Evidence — Duo Memory Namespace Isolation Fix

**Branch:** `fix/orca-memory-project-isolation` (base: `release/orca-research-rc1 @ 36948d2`)  
**Workspace:** `/home/augustine/orca-memory-isolation` (Orca repo ID: `191108a8-5e87-45e6-964e-148c26eb0970`)  
**Coordination:** Isolated local evidence files (`evidence/`), NOT the affected shared `duo-memory` namespace.

## 1. Native Orca Agent Sessions
| Role | Provider | Orca Session ID | Summary |
|---|---|---|---|
| Implementation Engineer | `codex` | `64c19e5d-d995-4520-bf72-08a6ebfd3b5b` | Implemented fail-closed binding, assertion-only `expected_project`, `_reject_foreign_refs`, per-project `fcntl.flock`, `validate_artifact_ref`, read-only `Vault.audit()`, and `test_memory_isolation.py`. (33/33 tests OK) |
| Independent Reviewer | `antigravity` | `435578cd-1827-4609-9bd9-6e78a34d9f0b` | Completed read-only security/architecture/regression review in `evidence/gemini_review.md`. Verdict: **PASS WITH LOW/MEDIUM NOTES (0 BLOCKER, 0 HIGH, 2 MEDIUM, 6 LOW)**. Independently re-ran 33/33 tests OK (`18.620s`). |

## 2. Independent Review Findings Summary
- **0 BLOCKER / 0 HIGH**
- **MEDIUM #1:** `_reject_foreign_refs()` distinguishes foreign-existing refs from missing refs and scans namespaces linearly (mitigated by UUID+SHA256 entropy).
- **MEDIUM #2:** Human-only CLI `review_proposal()` / `resolve_decision()` read `entries()` outside `_write_lock()` (not exposed via MCP).
- **LOW (6 notes):** Documented in `evidence/gemini_review.md` (legacy CLI/Vault bypass of `validate_project_binding()`, FastMCP ignoring unknown kwargs, `validate_artifact_ref()` default `project_root="."`, empty-dir audit noise, intermediate `mkdir` TOCTOU, 14 test methods vs 15 numbered specs).

## 3. Additional Independent Verification
- **Multiprocessing `fcntl.flock` test (OS processes, not threads):**
  - `MP_SAVES_OK: 6 OS processes, 3 alpha + 3 beta, zero leakage`
  - `MP_HANDOFF_RACE_OK: 1 winner, 3 cleanly rejected, 1 head, 0 forks`
  - `NO_DIR_ON_REJECTED_WRITE_OK`
- **Dual-server stdio MCP integration test (2 real subprocesses):**
  - `DUAL_STDIO_MCP_OK: Alpha->Alpha PASS, Beta->Beta PASS, Alpha->Beta REJECTED (read/search/handoff/expected_project), Beta->Alpha REJECTED`
- **Orca binding capability check (read-only):**
  - Confirmed `<userData>/mcp-servers/.orca/bot-tools.json` is host-level with optional `workspaces` field (`McpServerWorkspaces`). Live RC1 remains untouched (`workspaces=None`).

## 4. Production Protection Confirmation
- `/home/augustine/orca-research-rc1`: untouched
- `~/.config/orca/mcp-servers/.orca/bot-tools.json`: untouched
- `/home/augustine/orca-projects/*`: untouched
- No merge to `main`, no Orca restart, no production DB migration performed.
