"""Unit tests for MP-Gated Stock Phase 1 Point-in-Time Stock Relation Engine."""
from __future__ import annotations

import math
import unittest

import numpy as np
import pandas as pd

from stock_relation_engine import compute_stock_relations


def _make_synthetic_bars(seed: int = 42, n_days: int = 160) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, str]]]:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-06-01", periods=n_days).strftime("%Y-%m-%d").tolist()

    market_r = rng.normal(0.0005, 0.012, size=n_days)
    # Leader stock B leads target stock A by 1 session
    b_idio = rng.normal(0.0, 0.015, size=n_days)
    b_r = 0.8 * market_r + b_idio

    a_idio = np.zeros(n_days)
    a_idio[1:] = 0.65 * b_idio[:-1] + rng.normal(0.0, 0.010, size=n_days - 1)
    a_r = 0.9 * market_r + a_idio

    # Unrelated stock C
    c_r = 0.5 * market_r + rng.normal(0.0, 0.014, size=n_days)
    # Missing-data stock D (drop 45% of recent bars)
    d_r = 0.7 * market_r + 0.5 * a_idio + rng.normal(0.0, 0.010, size=n_days)

    def _to_df(sid: str, rets: np.ndarray, turnover_base: float, drop_mask: np.ndarray | None = None) -> pd.DataFrame:
        closes = 100.0 * np.exp(np.cumsum(rets))
        df = pd.DataFrame({
            "date": dates,
            "stock_id": sid,
            "open": closes * 0.998,
            "high": closes * 1.01,
            "low": closes * 0.99,
            "close": closes,
            "volume": 1_000_000.0,
            "turnover_value": turnover_base * (1.0 + rng.uniform(-0.1, 0.1, size=n_days)),
        })
        if drop_mask is not None:
            df = df.loc[~drop_mask].reset_index(drop=True)
        return df

    drop_d = np.zeros(n_days, dtype=bool)
    drop_d[-60::2] = True  # remove half of recent 60 days

    bars = {
        "0050": _to_df("0050", market_r, 5e9),
        "AAA": _to_df("AAA", a_r, 2e9),
        "BBB": _to_df("BBB", b_r, 8e9),
        "CCC": _to_df("CCC", c_r, 1e9),
        "DDD": _to_df("DDD", d_r, 5e8, drop_mask=drop_d),
    }
    meta = {
        "0050": {"stock_id": "0050", "stock_name": "Proxy", "industry_category": "ETF", "thematic_group": "市場代理ETF"},
        "AAA": {"stock_id": "AAA", "stock_name": "Target", "industry_category": "Tech", "thematic_group": "G1"},
        "BBB": {"stock_id": "BBB", "stock_name": "Leader", "industry_category": "Tech", "thematic_group": "G1"},
        "CCC": {"stock_id": "CCC", "stock_name": "Other", "industry_category": "Fin", "thematic_group": "G2"},
        "DDD": {"stock_id": "DDD", "stock_name": "Sparse", "industry_category": "Tech", "thematic_group": "G1"},
    }
    return bars, meta


class TestStockRelationEngine(unittest.TestCase):
    def test_zero_lookahead_invariance(self):
        bars, meta = _make_synthetic_bars()
        cutoff = bars["AAA"]["date"].iloc[120]
        r1 = compute_stock_relations(bars, meta, cutoff_date=cutoff, target_id="AAA", proxy_id="0050", supply_chain_edges=[])

        # Violently mutate all future rows (> cutoff)
        mutated = {}
        for sid, df in bars.items():
            m = df.copy()
            mask = m["date"] > cutoff
            m.loc[mask, "close"] = m.loc[mask, "close"] * 10.0
            m.loc[mask, "turnover_value"] = m.loc[mask, "turnover_value"] * 50.0
            mutated[sid] = m

        r2 = compute_stock_relations(mutated, meta, cutoff_date=cutoff, target_id="AAA", proxy_id="0050", supply_chain_edges=[])
        self.assertEqual(r1["edges"], r2["edges"])
        self.assertEqual(r1["leader_ranking_top10"], r2["leader_ranking_top10"])
        self.assertEqual(r1["sector_breadth"], r2["sector_breadth"])

    def test_target_excluded_and_weights_sum_to_one(self):
        bars, meta = _make_synthetic_bars()
        cutoff = bars["AAA"]["date"].iloc[-1]
        rep = compute_stock_relations(bars, meta, cutoff_date=cutoff, target_id="AAA", proxy_id="0050", supply_chain_edges=[])
        peer_ids = [e["peer_id"] for e in rep["edges"]]
        self.assertNotIn("AAA", peer_ids)
        self.assertNotIn("0050", peer_ids)
        self.assertAlmostEqual(rep["weights_summary"]["equal_weight_sum"], 1.0, places=6)
        self.assertAlmostEqual(rep["weights_summary"]["liquidity_value_weight_sum"], 1.0, places=6)
        self.assertAlmostEqual(rep["weights_summary"]["dynamic_stat_weight_sum"], 1.0, places=6)
        # Official Tech peers excluding AAA should be BBB + DDD = 2
        self.assertEqual(rep["sector_breadth"]["official_industry"]["n_peers"], 2)

    def test_missing_data_confidence_degradation(self):
        bars, meta = _make_synthetic_bars()
        cutoff = bars["AAA"]["date"].iloc[-1]
        rep = compute_stock_relations(bars, meta, cutoff_date=cutoff, target_id="AAA", proxy_id="0050", supply_chain_edges=[])
        by_id = {e["peer_id"]: e for e in rep["edges"]}
        self.assertLess(by_id["DDD"]["windows"]["60d"]["confidence"], 0.6)
        self.assertEqual(by_id["BBB"]["windows"]["60d"]["confidence"], 1.0)

    def test_asymmetric_lead_lag_detects_leader(self):
        bars, meta = _make_synthetic_bars(seed=7, n_days=200)
        cutoff = bars["AAA"]["date"].iloc[-1]
        rep = compute_stock_relations(bars, meta, cutoff_date=cutoff, target_id="AAA", proxy_id="0050", supply_chain_edges=[])
        by_id = {e["peer_id"]: e for e in rep["edges"]}
        net_b_to_a = by_id["BBB"]["windows"]["60d"]["net_lead_lag_peer_to_target"]
        self.assertIsNotNone(net_b_to_a)
        self.assertGreater(net_b_to_a, 0.15)


if __name__ == "__main__":
    unittest.main()
