# Asynchronous Research Issues & Handoff Log

Used as the shared GitHub handoff channel between DuoAI implementation and independent reviewers (including Dot).
Review this file at meaningful checkpoints; do not restart extensive RL campaigns solely for logged evaluation caveats.

## Open Issues (Required Before Any Future Learned-Policy Promotion)

### RI-001 — Shared RNG Evaluation Confound (E017)
- **Source:** Independent review (Dot)
- **Finding:** E017 (and E008–E016) reused `s + 999` across `final_test` evaluations for `default` and `codex_favored` regimes, creating correlated evaluation trajectories across conditions.
- **Required Fix (when evaluating a promotion candidate):** Use independent, regime-disjoint evaluation RNG streams (e.g., hash of `(regime, split, policy_epoch, seed)`) and record per-episode seed manifests.
- **Status:** OPEN (blocking future learned-policy promotion claims; non-blocking for product execution/Discord work).

### RI-002 — Repeated Exposure of `final_test` Conditions
- **Source:** Independent review (Dot)
- **Finding:** `final_test` (`FINAL_TEST_SPECS_V2`) was repeatedly inspected across E008, E009, E010, E011, E012, E013, E016, and E017. It is therefore **dev-exposed**, not a sealed holdout.
- **Required Fix (when evaluating a promotion candidate):** Construct a fresh, sealed, independently authored evaluation suite before making any generalization or promotion claim.
- **Status:** OPEN (blocking future learned-policy promotion claims; non-blocking for product execution/Discord work).

### RI-004 — Genuine Black-Box Recovery Gap in `dispatch17` / `dual_host15` (DHE-002)
- **Source:** Independent review of `a352d32` + read-only audit ([DHE-002_BLACKBOX_GAP_AUDIT.md](DHE-002_BLACKBOX_GAP_AUDIT.md))
- **Finding:** `dhe002_runtime_eval.py` directly updated `dispatch17` and restarted workers. The real `dispatch17` runtime does **not** yet autonomously verify SHA-256 checkpoints, quarantine corrupted checkpoints, or auto-resume a `SIGKILL`ed worker via a black-box HTTP `/runtime19` submission; `dual_host15` stops at `UNKNOWN` (`mark_unknown()`).
- **Progress:** Added general-purpose, identity-bound `engine/recovery_contract.py` (`task_id`, `input_version`, `context_fp`, partial artifact SHA-256, and all 5 capability-aware recovery strategies with fencing/side-effect protection; tested in `engine/test_recovery_contract.py`).
- **Status:** `IN_PROGRESS` (remains **OPEN** and blocks `DHE-003` until wired into `dispatch17`/`runtime19` and independently accepted black-box over HTTP `/runtime19`).

## Resolved Findings
- **RI-000 (E005/E007 self-inflicted recovery bonus):** Fixed in `b760841` follow-up (`env_fault=False` on `missing_tool`; `replan` sets `recovered=1` only when `context_complete` was `0`).
- **RI-000b (DiscordCompanion `runtime19.submit()` contract & hardening):** Fixed in `1d823ed` & `01feec0` (projectless `project_id=None`, `SQLiteApprovalStore`, `allow_dm=False`, mention/secret redaction).
- **RI-003 (6b3700a verification & authorization audit — 6 items):** Resolved in follow-up commit:
  1. Allowlisted deterministic commands (`git status/log/diff/rev-parse`, `pytest`, `python -m unittest/pytest/py_compile`; rejects `python -c` & arbitrary binaries).
  2. Recomputed reviewer candidates *after* failover so no model reviews its own output.
  3. Separated peer agreement (`reward=0.25`, `COMPLETED_PEER_AGREED`) from objective verification (`reward=1.0`).
  4. Non-blocking separate control lock (`_ctl_lock_path`) + stage-boundary interrupt checks for responsive pause/cancel mid-tick.
  5. Re-verified revised `swarm` output with independent reviewer before accepting.
  6. Strict JSON schema validation in `_parse_semantic_review()` (exact `bool`, non-empty `summary`, non-empty `disagreement` when `agrees=False`).
