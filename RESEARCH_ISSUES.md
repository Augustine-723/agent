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

## Resolved Findings
- **RI-000 (E005/E007 self-inflicted recovery bonus):** Fixed in `b760841` follow-up (`env_fault=False` on `missing_tool`; `replan` sets `recovered=1` only when `context_complete` was `0`).
- **RI-000b (DiscordCompanion `runtime19.submit()` contract & hardening):** Fixed in `1d823ed` & `01feec0` (projectless `project_id=None`, `SQLiteApprovalStore`, `allow_dm=False`, mention/secret redaction).
