"""Unit and realism tests for TWSE simulation, block bootstrap, and paper ledger."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import financial_simulation as fs


def _synth_df(n=260, seed=7):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2025-11-01", periods=n, freq="B")
    closes = 100.0 * np.exp(np.cumsum(rng.normal(0.001, 0.02, n)))
    opens = closes * np.exp(rng.normal(0.0, 0.005, n))
    highs = np.maximum(opens, closes) * (1.0 + np.abs(rng.normal(0.005, 0.004, n)))
    lows = np.minimum(opens, closes) * (1.0 - np.abs(rng.normal(0.005, 0.004, n)))
    vols = rng.integers(1000, 5000, n) * 1000
    return pd.DataFrame({"date": dates, "open": opens, "high": highs, "low": lows, "close": closes, "volume": vols})


class TestFinancialSimulation(unittest.TestCase):
    def test_next_session_open_execution_and_costs_and_oos_windows(self):
        df = _synth_df(260)
        res = fs.run_causal_backtest(df, signal_name="ma20_breakout_hold5", execution_scenario="next_session_open", oos_windows=5)
        self.assertEqual(len(res["chronological_oos_windows"]), 5)
        self.assertEqual(res["baselines"]["no_trade"]["net_return"], 0.0)
        self.assertGreater(res["cost_model"]["round_trip_cost_pct"], 0.5)
        # Every trade's entry_date must be strictly after its signal_date (zero look-ahead!)
        for tr in res["trades_preview"]:
            self.assertGreater(tr["entry_date"], tr["signal_date"])

    def test_after_hours_optimistic_vs_conservative_fill(self):
        df = _synth_df(260)
        opt = fs.run_causal_backtest(df, execution_scenario="after_hours_fixed", after_hours_fill_rate=1.0, seed=1)
        cons = fs.run_causal_backtest(df, execution_scenario="after_hours_fixed", after_hours_fill_rate=0.4, seed=1)
        self.assertEqual(opt["unfilled_orders"], 0)
        self.assertLessEqual(cons["filled_trades"], opt["filled_trades"])

    def test_block_bootstrap_10k_reproducible(self):
        df = _synth_df(260)
        b1 = fs.run_block_bootstrap(df, horizon_days=20, n_paths=10000, block_len=5, seed=123)
        b2 = fs.run_block_bootstrap(df, horizon_days=20, n_paths=10000, block_len=5, seed=123)
        self.assertEqual(b1["quantiles"], b2["quantiles"])
        self.assertEqual(b1["n_paths"], 10000)
        self.assertIn("NOT independent empirical", b1["independent_evidence_warning"])

    def test_paper_ledger_prevents_retroactive_settlement(self):
        with tempfile.TemporaryDirectory() as td:
            led = fs.PaperTradeLedger(Path(td) / "paper.sqlite")
            rec = led.record_decision(
                trade_id="pt-001",
                stock_id="3017",
                direction="LONG",
                execution_scenario="next_session_open",
                decision_ts="2026-12-29T10:00:00+08:00",
                entry_price=2455.0,
                rationale="Virtual educational trade test.",
            )
            self.assertEqual(len(rec["decision_sha256"]), 64)
            # Reject outcome earlier than decision
            with self.assertRaises(ValueError):
                led.settle(trade_id="pt-001", outcome_ts="2026-12-28T13:30:00+08:00", exit_price=2500.0)
            # Valid later outcome succeeds with net costs deducted
            settled = led.settle(trade_id="pt-001", outcome_ts="2026-12-30T09:05:00+08:00", exit_price=2500.0)
            self.assertEqual(settled["status"], "SETTLED")
            self.assertLess(settled["net_return"], (2500.0 / 2455.0) - 1.0)


if __name__ == "__main__":
    unittest.main()
