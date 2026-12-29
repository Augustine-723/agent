# MP-Gated Stock — Point-in-Time Data Contract (`DATA_CONTRACT.md`)

## Source & Schema
- **Market Data**: FinMind `TaiwanStockPrice` (official finalized daily OHLCV, `Trading_Volume`, `Trading_money`).
- **Security Master**: FinMind `TaiwanStockInfo` (`stock_id`, `stock_name`, `market`, `industry_category`).
- **Market Proxy**: `0050` (元大台灣50 ETF) for market-residual return regression (explicitly labeled as an ETF proxy, not total-return TAIEX).
- **Columns per bar**: `date (ISO YYYY-MM-DD), stock_id, open, high, low, close, volume (shares), turnover_value (TWD)`.

## Point-in-Time (PIT) & Leakage Invariants
1. **Strict Cutoff**: For any `cutoff_date`, every correlation, residualization, lead-lag, liquidity, breadth, and leader statistic consumes **strictly `date <= cutoff_date`**.
2. **No Target Leakage**: Target stock `i` is **excluded** from its own peer benchmark (`peers = universe - {i}`).
3. **Missing-Data Awareness**: Missing trading days are aligned via outer date index without forward-filling returns; every edge reports `n_overlap_days` and `confidence = min(1.0, n_overlap_days / window)`.
4. **Liquidity Proxy Disclosure**: Free FinMind daily endpoints do not include historical float-adjusted market capitalization; **`liquidity_value_weight`** uses trailing 20-session median `Trading_money` (TWD) and is explicitly labeled as a **liquidity proxy**, never misrepresented as market cap.
5. **Documented Supply-Chain Edges**: Static thematic/supply-chain links are tagged `source_kind: "documented_supply_chain"` and kept strictly distinct from `source_kind: "official_classification"` and `source_kind: "statistical_correlation"`.
6. **Immutability**: Cached snapshots include exact SHA-256 checksums inside `data/mp_gated_stock_snapshot/manifest.json`.
