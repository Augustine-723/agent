# Gemini Independent Security, Architecture & Regression Review

- **Target:** Duo Memory MCP Project Namespace Isolation Fix
- **Repo / Branch:** `/home/augustine/orca-memory-isolation` (`fix/orca-memory-project-isolation`)
- **Reviewed Files (read-only):**
  - `engine/shared_memory14.py`
  - `engine/shared_memory_cli14.py`
  - `engine/shared_memory_mcp14.py`
  - `engine/test_memory_isolation.py`
  - `evidence/codex_impl_summary.txt`
- **Overall Verdict:** **PASS WITH LOW/MEDIUM NOTES** — No **BLOCKER** or **HIGH** findings. Fail-closed namespace isolation is solid and all 33 tests pass.

---

## Findings Summary

| # | Severity | Area | Summary |
|---|----------|------|---------|
| 1 | **MEDIUM** | Leakage / Lock-held Perf | `_reject_foreign_refs()` creates a cross-namespace existence oracle on `memory_read(ref=...)` and performs an O(N) namespace scan (including while holding `_write_lock`). |
| 2 | **MEDIUM** | Atomicity (CLI-only) | `review_proposal()` and `resolve_decision()` read `self.entries()` outside `_write_lock()`, creating a read-check-write TOCTOU window under concurrent human CLI invocations. |
| 3 | **LOW** | Defense-in-depth | Raw `Vault` methods, `context()`, and CLI `status`/`review`/`resolve` bypass `validate_project_binding()` for backward compatibility with legacy/personal records. |
| 4 | **LOW** | MCP Input Strictness | FastMCP silently ignores unknown kwargs (`project_id`, `personal`) instead of rejecting them explicitly (isolation itself holds). |
| 5 | **LOW** | Artifact Validation | Module-level `validate_artifact_ref()` defaults `project_root="."` (CWD), is not yet wired into `save`/`handoff`, does not reject `0x7f` (DEL) or cap length, and requires caller-side `O_NOFOLLOW` to avoid post-check symlink swaps. |
| 6 | **LOW** | Audit False Positive | `Vault.audit()` flags valid newly-locked or notes-only project directories (no `entries/*.md` yet) as both `ambiguous_ownership` and `invalid_bindings`. |
| 7 | **LOW** | Locking Hardening | Minor TOCTOU window between `folder()` symlink check and `mkdir(parents=True)` on intermediate dirs (final `.lock` itself is protected by `O_NOFOLLOW`); `fcntl` is POSIX-only. |
| 8 | **LOW** | Test Count & Gaps | `engine/test_memory_isolation.py` contains **14** test methods (not 15) and omits a few edge-case assertions (listed in §7). |

---

## Detailed Review by Boundary

### 1. Fail-Closed `--project` Binding — **OK** (Note: LOW #3)
- `validate_project_binding()` (`engine/shared_memory14.py:26-32`) rejects `None`, non-strings, empty/whitespace strings, trailing dots, slashes, path traversal, and any character outside `[A-Za-z0-9][A-Za-z0-9_.-]{0,119}` (via `re.fullmatch`, so trailing newlines are also rejected).
- Reserved names (`default`, `global`, `shared`, `personal`) are checked case-insensitively (`project.lower() in RESERVED_PROJECTS`).
- `shared_memory_mcp14.py` requires `--project` at CLI startup, validates immediately inside `server()`, and exits with argparse code `2` on `ValueError`.
- Case-sensitivity safety: `_scope()` hashes the exact project name into the directory suffix (`p-<lower>-<sha256[:16]>`), preventing collisions on case-insensitive filesystems.
- **LOW #3:** Direct `Vault` callers, `context()`, and CLI `status`/`review`/`resolve` remain un-gated by `validate_project_binding()` to preserve backward compatibility with historical `personal`/reserved records (documented in `evidence/codex_impl_summary.txt`).

### 2. No Caller-Supplied `project_id` Override — **OK** (Note: LOW #4)
- All 6 MCP tools (`memory_search`, `memory_read`, `memory_save`, `memory_handoff`, `memory_resume`, `memory_status`) accept only `expected_project: str | None = None` as a project parameter; `project_id` and `personal` are absent.
- Every tool invokes `assert_project(expected_project)` before touching `vault`, raising `PROJECT_NAMESPACE_MISMATCH: caller assertion does not match bound project` whenever `expected_project is not None and expected_project != project` (including `""` and `" "`).
- **LOW #4:** Unknown kwargs such as `project_id=BETA` or `personal=True` are silently dropped by FastMCP/Pydantic rather than raising an error. They cannot override the bound `project`, so isolation holds.

### 3. No Cross-Project Leakage — **MEDIUM #1** / **OK**
- `memory_search` and `memory_resume` pass `include_personal=False`; `memory_resume` also pops `"personal"` from the returned dict, and `blocked` ignores `None` so personal pending/conflict states cannot flip `status` to `NEEDS_USER`.
- `memory_read` reads only `project` and returns `{"project": ...}` without `"personal"`.
- `REFERENCE_MISMATCH` never reveals the foreign project name, path, or entry body.
- Malformed `ref` strings fail `REF.fullmatch(ref)` and return `"entry not found in selected scope"`.
- **MEDIUM #1 (Existence Oracle & O(N) Lock-Held Scan):** `_reject_foreign_refs()` (`engine/shared_memory14.py:130-149`) distinguishes refs that exist in another namespace (`PROJECT_NAMESPACE_MISMATCH`) from refs that do not exist anywhere (`entry not found in selected scope`). Practical exploitability is low due to 128-bit UUIDv4 + 256-bit SHA-256 entropy, but it is a strict existence oracle for already-observed refs. It also iterates over every namespace directory in `_namespaces()` on missing parents and inside `handoff()`/`resolve_handoff()` **while holding `_write_lock`**.

### 4. Per-Project `fcntl.flock` Locking Atomicity & Ordering — **OK** (Notes: MEDIUM #2, LOW #7)
- `_write_lock()` (`engine/shared_memory14.py:171-180`) locks the per-project `.lock` directory using `os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)` and `fcntl.flock(fd, fcntl.LOCK_EX)`, closing the fd in `finally`.
- **Deadlock risk: None.** No locked method acquires another lock or nests `_write_lock()`; no method ever locks two projects simultaneously.
- `handoff()` and `resolve_handoff()` perform `_reject_foreign_refs()`, `entries()`, head checks, and `_publish()` atomically under `_write_lock(project)`.
- **MEDIUM #2 (CLI-only):** `review_proposal()` (`:311-321`) and `resolve_decision()` (`:323-331`) call `self.entries(project)` outside `_write_lock(project)` before calling `_append()`. Concurrent CLI runs could record duplicate decisions.
- **LOW #7:** A small TOCTOU window exists between `folder()`'s `is_symlink()` checks and `path.mkdir(parents=True, exist_ok=True)` on intermediate directories; the final `.lock` directory itself is protected atomically by `O_NOFOLLOW`. `fcntl` is POSIX-only.

### 5. `validate_artifact_ref()` Edge Cases — **OK** (Note: LOW #5)
- Blocks URL-encoded traversal (`%`), backslashes (`\`), URI schemes (`:`), query/fragment (`?`, `#`), control characters (`ord(c) < 32`, including `\x00`), empty/`.`/`..` segments, absolute paths (`/etc/passwd`, `artifact://p//etc/passwd`), uppercase `ARTIFACT://`, case-mismatched owner (`artifact://Project-Alpha/...`), and symlinks in both `project_root` ancestors and target path components.
- `Vault.validate_artifact_ref()` supplies resolved `self.folder(project)` as `project_root`, preventing false positives on symlinked system roots (e.g., `/var` on macOS).
- **LOW #5:** Direct module-level calls default to `project_root="."` (CWD); helper is not yet invoked automatically inside `save()`/`handoff()`; does not reject `0x7f` (DEL) or bound string length; post-check opens should use `O_NOFOLLOW`.

### 6. `Vault.audit()` Read-Only Guarantees & Issue Detection — **OK** (Note: LOW #6)
- **Strictly read-only:** Only performs `is_symlink`, `is_dir`, `exists`, `iterdir`, `glob`, and `_entry()` (`stat`/`read_bytes`). Never creates files/dirs, acquires locks, or mutates state.
- Detects all 4 issue classes:
  - `cross_project_parent_links`: handoff parent matches an entry in another namespace.
  - `orphaned_handoffs`: handoff parent is not a handoff in the same namespace (missing, foreign-only, or non-handoff).
  - `ambiguous_ownership`: parse/read failure, non-canonical `meta["project"]` for the containing namespace, unverified namespace, or duplicate `ref` across multiple namespaces.
  - `invalid_bindings`: symlinked/non-dir `projects`, symlinked namespace or `entries`, `personal` namespace, invalid/reserved `meta["project"]`, or unverified namespace.
- **LOW #6:** A valid project directory containing only `.lock/` or approved `.md` notes and zero `entries/*.md` files has `verified = False`, causing `audit()` to report it in both `ambiguous_ownership` and `invalid_bindings`.

### 7. Backward Compatibility & Test Completeness — **OK** (Note: LOW #8)
- Independent test run command (from `engine/`):
  `/home/augustine/DuoAI-dev/.venv/bin/python -m unittest test_memory_isolation test_memory14 test_shared_memory14 test_memory_integration14`
  Result: **`Ran 33 tests in 18.620s — OK`** (only existing Pydantic `lifespan` forward-ref warning observed).
- **LOW #8:** `engine/test_memory_isolation.py` contains **14** test methods (not 15 as stated in the review brief; `check_save_resume` is a helper):
  1. `test_alpha_save_resume`
  2. `test_beta_save_resume`
  3. `test_alpha_cannot_read_beta_by_ref`
  4. `test_alpha_cannot_discover_beta_via_search`
  5. `test_alpha_cannot_resume_beta_handoffs`
  6. `test_alpha_cannot_use_beta_parent`
  7. `test_forged_assertion_rejected_on_all_tools`
  8. `test_missing_and_reserved_bindings_fail_closed`
  9. `test_concurrent_writes_do_not_fork_or_mix_projects`
  10. `test_same_project_codex_gemini_handoffs`
  11. `test_read_only_audit_keeps_legacy_records_intact`
  12. `test_restart_preserves_binding`
  13. `test_audit_flags_ambiguous_ownership_without_migration`
  14. `test_artifact_refs_stay_inside_project`
- Suggested additional test cases (non-blocking):
  - `expected_project=""` and `" "` rejected with `PROJECT_NAMESPACE_MISMATCH`.
  - Symlinked `.lock` directory rejected; symlinked `projects/` and namespace dirs flagged by `audit()`.
  - `validate_artifact_ref()` with `\x00`, `?`, `#`, uppercase `ARTIFACT://`, case-mismatched owner, and double slash.
  - `memory_resume` returning `READY` even when `personal/` has a pending proposal.
  - CLI `--project ""` and `--project " "` exiting with code `2`.
