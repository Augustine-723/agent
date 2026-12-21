# Duo Memory MCP Project Namespace Isolation — Acceptance Report

**Branch:** `fix/orca-memory-project-isolation` (base: `release/orca-research-rc1 @ 36948d2`)  
**Workspace:** `/home/augustine/orca-memory-isolation`  
**Status:** **GO (Ready for User-Authorized Activation)** — **0 BLOCKER, 0 HIGH** findings; production `/home/augustine/orca-research-rc1` and `~/.config/orca` remain untouched.

## 1. Root Cause
- The live `duo-memory` MCP server bound statically to a shared namespace (`duo-orca-research`), allowing `wuwa-mainquest-assist` handoffs to link to an unrelated `final_CC_2026` parent handoff (`a9783e2d35934ad29089556ea7784ff1`).
- `shared_memory_mcp14.py` did not reject blank/reserved `--project` names (`default`, `global`, `shared`, `personal`) and exposed `personal` memory by default.
- `Vault.handoff()` lacked a per-project OS lock (`fcntl.flock`), creating a race window under concurrent multi-agent writes.

## 2. Selected Architecture (Option A — Immutable Server-Side Binding)
Rather than adding a caller-supplied `project_id` parameter (which would allow forged namespace switching), each MCP server instance binds immutably to one validated `--project` at startup:
- **Fail-closed startup binding:** rejects `None`, empty/whitespace, invalid IDs, and reserved names (`default`, `global`, `shared`, `personal`).
- **Assertion-only `expected_project`:** added to all 6 MCP tools (`memory_status`, `memory_resume`, `memory_save`, `memory_handoff`, `memory_read`, `memory_search`); mismatch raises `PROJECT_NAMESPACE_MISMATCH: caller assertion does not match bound project`.
- **Generic cross-project rejection:** `_reject_foreign_refs()` raises `PROJECT_NAMESPACE_MISMATCH: reference does not belong to the bound project namespace` without leaking the foreign project's ID or text.
- **No implicit `personal` fallback** on MCP tools (`include_personal=False`).
- **Per-project `fcntl.flock` lock** (with `O_NOFOLLOW` on `.lock`) around `save()` and `handoff()`.
- **`validate_artifact_ref(project, ref)`** rejects `..`, absolute paths, backslashes, URL-encoding/query/fragment chars, control chars, symlinks, and cross-project `artifact://` URIs.

## 3. Threat Model & Limitations
- **Protected:** Accidental cross-project handoffs, forged caller `expected_project` assertions, cross-project ref reads/searches, artifact path escapes, concurrent multi-process handoff forks.
- **NOT protected (out of scope without OS isolation):** Malicious same-user local processes with direct filesystem access to the vault directory.
- **Orca binding capability (verified read-only):** Orca's `bot-tools.json` is host-level (`~/.config/orca/mcp-servers/.orca/bot-tools.json`), supporting optional `workspaces` scoping (`McpServerWorkspaces`). Live RC1 currently sets `workspaces=None` (global), so activation must register separate project-bound MCP entries (`duo-memory-<project>`) scoped to each workspace.
- **Accepted residual risks (Gemini review MEDIUM):**
  1. `_reject_foreign_refs()` creates a narrow existence oracle for already-known `uuid32:sha256` refs and scans namespaces linearly.
  2. Human-only CLI methods `review_proposal()` / `resolve_decision()` read `entries()` outside `_write_lock()` (not exposed via MCP).

## 4. Verified Test Evidence
- **Unit & Integration Suites (Codex + independent Gemini re-run):**
  - `test_memory_isolation`, `test_memory14`, `test_shared_memory14`, `test_memory_integration14`: **33/33 OK**
  - RC1 suites (`test_orca_phase1`, `test_duo_research_mcp`, `test_orca_phase4`): run alongside this RC.
- **Multiprocessing `fcntl.flock` Verification (Real OS Processes):**
  - `MP_SAVES_OK`: 6 OS processes (3 Alpha + 3 Beta), zero leakage.
  - `MP_HANDOFF_RACE_OK`: 4 racing OS processes → 1 winner, 3 cleanly rejected, 1 head, 0 forks.
  - `NO_DIR_ON_REJECTED_WRITE_OK`: rejected secret write creates no project directory.
- **Real Dual-Server stdio MCP Integration Test:**
  - `DUAL_STDIO_MCP_OK`: two real `shared_memory_mcp14.py` subprocesses (`project-alpha`, `project-beta`) verified `Alpha->Alpha PASS`, `Beta->Beta PASS`, `Alpha->Beta REJECTED` (`memory_read`, `memory_search`, `memory_handoff`, forged `expected_project`), `Beta->Alpha REJECTED`.
