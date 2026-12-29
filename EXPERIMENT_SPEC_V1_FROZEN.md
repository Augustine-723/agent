# MP-Gated Stock — Frozen Minimal v1 Experiment Specification (`EXPERIMENT_SPEC_V1_FROZEN.md`)

**Status:** `FROZEN_V1_PRE_CONFIRMATION` (2026-12-29)  
**Verified Baseline Commit:** `4c4a4010da6103483d73ac60e4525e107aace510`  
**Research Gates:** `RI-001 = OPEN`, `RI-002 = OPEN`  
**Model Training Authorization:** `GNN = FALSE`, `DQN = FALSE`

## 1. Research Consensus & Unresolved Disagreements
- **Consensus**:
  1. Strict causal PIT computation (`date <= cutoff_date`), target & `0050` excluded from peer sets, and 6-decimal parity between fast matrix extraction and `compute_stock_relations` (verified 11/11 tests at `4c4a401`).
  2. Test inexpensive linear predictive value (**Gate 0 Ridge IC**) BEFORE authorizing any GNN or DQN training.
  3. Preserve negative findings; do not promote complex models when linear/baseline evidence is inconclusive.
- **Unresolved Disagreements / Open Methodological Items**:
  1. **Intraday PIT Availability**: Snapshot CSVs contain finalized daily EOD bars (`TaiwanStockPrice`) with NO archived intraday `published_at` / `ingested_at` timestamp. Date truncation proves EOD causality only (valid for `next_session_open` after TWSE close), **not** intraday point-in-time availability.
  2. **Window Stability vs Predictive IC**: The 4 inspected 2026 rolling cutoffs (`2026-04-07`, `2026-07-02`, `2026-09-29`, `2026-12-28`) showed moderate Top-5 anchor Spearman (`+0.31`) and Top-5 residual shrinkage (`+0.336 -> +0.200`). It remains unproven whether dynamic peer signals add incremental forward-return IC beyond equal-weight peers or own-stock technicals.
  3. **Action-Space Semantics (`HOLD` vs `CASH`/`LONG`)**: See Section 3 below.

## 2. Exploratory vs Confirmation Data Hygiene
- **EXPLORATORY_DIAGNOSTIC (already inspected — NOT untouched holdout):**
  - The 4 rolling 2026 cutoffs (`2026-04-07`, `2026-07-02`, `2026-09-29`, `2026-12-28`) and the `data/mp_gated_stock_snapshot/` window ending `2026-12-28`.
  - Any Gate 0 Ridge IC run on this snapshot is strictly labeled **`EXPLORATORY_DIAGNOSTIC`**.
- **Untouched Final Confirmation Holdout (future requirement):**
  - Must be a genuinely unseen, externally sealed forward period or separate out-of-sample date range NOT inspected during feature/window design (keeping `RI-002 = OPEN`).

## 3. Action-Space Clarification: `HOLD` vs `CASH`/`LONG`
- Existing `stock_rl.on_demand_q` and `PaperTradeLedger` use **target-position semantics** `{CASH (0%), LONG (100%)}`:
  - `CASH → CASH`: stay flat (0 cost).
  - `LONG → LONG`: **hold position (0 cost)**.
  - `CASH → LONG`: enter long (commission + slippage).
  - `LONG → CASH`: exit to cash (commission + 0.30%/0.10% sell tax + slippage).
- **Conclusion**: `HOLD` is **NOT** a distinct action under target-position semantics — it is identically represented by repeating the current state. Expanding the action space to `{CASH, LONG, HOLD}` is deferred unless an explicit delta-order, partial-sizing, or hysteresis/cooldown rule is separately justified.

## 4. Gate 0 Ridge IC Predeclared Protocol
- **Universe**: 30 representative TWSE/TPEx stocks (`0050` strictly used as market-return proxy only).
- **Target**: Forward 5-session executable return $y_i(t) = \ln(O_i(t+6) / O_i(t+1))$ (`next_session_open` entry).
- **Split**: Chronological 50% Train / `5`-session purge gap / remaining Diagnostic Eval (`EXPLORATORY_DIAGNOSTIC`). Scaler fit on Train only.
- **Model**: Closed-form Ridge regression (`alpha = 100.0`, predeclared; no grid search on eval).
- **Predeclared Comparisons**:
  - `B0_own_tech`: own-stock causal features (`r_1d, r_5d, r_20d, vol_20d, dist_ma20`).
  - `B1_own_plus_equal_peer`: `B0` + equal-weight peer features (`peer_eq_r1, peer_eq_r5, peer_eq_r20, peer_breadth_ma20`).
  - `C1_own_plus_rel_gated`: `B0` + dynamic PIT residual-corr & lead-lag peer features (`peer_dyn_r1, peer_dyn_r5, peer_dyn_r20, peer_lead_r1, peer_breadth_ma20`).
- **Statistics**: Daily cross-sectional Spearman Rank IC, **Newey-West (lag=5) HAC** SE/t-stat/95% CI, non-overlapping every-5th-day Rank IC, and paired `C1 - B0` / `C1 - B1` ΔIC.
- **Decision Rule**: `PASS_TO_PHASE2` only if BOTH `C1 - B0` and `C1 - B1` have Newey-West 95% CI lower bound `> 0`; otherwise emit `FAIL_OR_INCONCLUSIVE_DO_NOT_PROMOTE_GNN`.
