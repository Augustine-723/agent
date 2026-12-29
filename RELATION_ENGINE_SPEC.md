# MP-Gated Stock — Stock Relation Engine Specification (`RELATION_ENGINE_SPEC.md`)

## Mathematical Definitions (Strictly Causal, `t <= cutoff`)

Let $r_i(t) = \ln(C_i(t) / C_i(t-1))$ be the daily log return of stock $i$, and $r_m(t)$ the `0050` market-proxy log return.

1. **Rolling Return Correlation** ($W \in \{20, 60, 120\}$):
   $$\rho_{ij}^{(W)} = \operatorname{corr}\bigl(r_i[t-W+1:t],\; r_j[t-W+1:t]\bigr)$$
   Reported with exact `n_overlap` and `confidence = min(1, n_overlap / W)`.

2. **Market-Residual Return & Correlation**:
   Over rolling window $W$, estimate OLS $\hat{\beta}_i = \operatorname{cov}(r_i, r_m) / \operatorname{var}(r_m)$ and $\hat{\alpha}_i = \bar{r}_i - \hat{\beta}_i \bar{r}_m$:
   $$\varepsilon_i(t) = r_i(t) - (\hat{\alpha}_i + \hat{\beta}_i r_m(t))$$
   $$\rho^{\text{res},(W)}_{ij} = \operatorname{corr}(\varepsilon_i, \varepsilon_j)$$
   Removes broad market beta so edges reflect **genuine sector/supply-chain co-movement**.

3. **Directional Lead-Lag (Asymmetric Edge)**:
   $$\lambda_{j \to i}^{(W)} = \operatorname{corr}\bigl(r_j(t-1),\; r_i(t)\bigr), \quad \text{net}_{j \to i}^{(W)} = \lambda_{j \to i}^{(W)} - \lambda_{i \to j}^{(W)}$$
   Positive $\text{net}_{j \to i}$ indicates stock $j$ statistically led stock $i$ by 1 trading session over window $W$.

4. **Dynamic Leader Identification**:
   Score each peer $j \ne i$ by mean net outward lead-lag $\overline{\text{net}}_{j \to \cdot}^{(60)}$ combined with log-liquidity rank.

5. **Three Peer Weighting Schemes Compared** (over `peers = universe \ {target}`):
   - **`equal_weight`**: $w_j = 1 / |P|$.
   - **`liquidity_value_weight`** (market-cap proxy): proportional to trailing 20d median daily turnover (`Trading_money`).
   - **`dynamic_stat_weight`**: softmax over `max(0, residual_corr_60) + 0.5 * max(0, net_lead_lag_60)` (gated by `confidence`).

6. **Sector Breadth & Relative Strength** (excluding target!):
   - `breadth_above_ma20`: fraction of same-sector peers with `close > MA20` (target excluded).
   - `peer_median_return_20d` & `target_relative_strength_20d = r_target_20d - peer_median_return_20d`.
