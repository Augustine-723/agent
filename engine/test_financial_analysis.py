"""Unit and negative-control tests for on-demand Taiwanese stock analysis capability."""
from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import financial_analysis as fa

_TZ = ZoneInfo("Asia/Taipei")


class _FakeResp:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _synth_ohlcv(n=260, end_date=None, base=100.0):
    end = end_date or datetime(2026, 12, 28, tzinfo=_TZ).date()
    dates = [end - timedelta(days=i) for i in range(n - 1, -1, -1)]
    rng = np.random.default_rng(42)
    closes = base + np.cumsum(rng.normal(0.1, 1.5, n))
    opens = closes - rng.normal(0.0, 0.5, n)
    highs = np.maximum(opens, closes) + np.abs(rng.normal(0.5, 0.5, n))
    lows = np.minimum(opens, closes) - np.abs(rng.normal(0.5, 0.5, n))
    vols = rng.integers(1000, 5000, n) * 1000
    return pd.DataFrame({"date": pd.to_datetime(dates), "open": opens, "high": highs, "low": lows, "close": closes, "volume": vols})


class TestFinancialAnalysis(unittest.TestCase):
    def test_invalid_stock_id_rejected(self):
        with self.assertRaises(ValueError):
            fa.fetch_stock_bundle("ABC", http_get=lambda *a, **k: _FakeResp(500, {}))
        with self.assertRaises(ValueError):
            fa.fetch_stock_bundle("12", http_get=lambda *a, **k: _FakeResp(500, {}))

    def test_unavailable_source_fails_closed(self):
        with self.assertRaises(RuntimeError):
            fa.fetch_stock_bundle("3017", http_get=lambda *a, **k: _FakeResp(503, {}))

    def test_stale_data_and_source_conflict_detected(self):
        old_end = datetime(2026, 11, 1, tzinfo=_TZ).date()
        df = _synth_ohlcv(60, end_date=old_end, base=200.0)
        rows = [
            {"date": str(r["date"].date()), "open": r["open"], "max": r["high"], "min": r["low"],
             "close": r["close"], "Trading_Volume": int(r["volume"])}
            for _, r in df.iterrows()
        ]
        last_close = float(df["close"].iloc[-1])

        def fake_get(url, params=None, **kw):
            if "TaiwanStockInfo" in str(params):
                return _FakeResp(200, {"data": [{"stock_id": "3017", "stock_name": "奇鋐", "type": "twse"}]})
            if "TaiwanStockPrice" in str(params):
                return _FakeResp(200, {"data": rows})
            if "getStockInfo.jsp" in url:
                # Deliberately conflicting prev_close (+5%)
                return _FakeResp(200, {"msgArray": [{"c": "3017", "y": str(last_close * 1.05), "z": "-", "d": "20261229", "t": "09:50:00"}]})
            return _FakeResp(200, {"data": []})

        b = fa.fetch_stock_bundle("3017", http_get=fake_get, now=datetime(2026, 12, 29, 10, 0, tzinfo=_TZ))
        self.assertTrue(b["is_stale"])
        self.assertTrue(b["source_conflict"])
        self.assertEqual(b["intraday"]["data_kind"], "intraday_no_last_match_tick")

    def test_insufficient_samples_refuses_invented_probability(self):
        # Strictly flat/descending data produces zero breakout events.
        dates = pd.date_range("2026-01-01", periods=60)
        closes = np.linspace(100, 80, 60)
        df = pd.DataFrame({"date": dates, "open": closes, "high": closes + 0.5, "low": closes - 0.5, "close": closes, "volume": np.full(60, 100000)})
        res = fa.evaluate_historical_breakouts(df, min_samples=10)
        self.assertTrue(res["insufficient_samples"])
        self.assertEqual(res["sample_count"], 0)
        self.assertEqual(res["horizons"], {})

    def test_zero_lookahead_and_chart_generation(self):
        df = _synth_ohlcv(260)
        ind1 = fa.compute_indicators(df)
        # Mutate the last 5 future bars dramatically
        df2 = df.copy()
        df2.loc[df2.index[-5:], "close"] *= 3.0
        df2.loc[df2.index[-5:], "high"] *= 3.0
        ind2 = fa.compute_indicators(df2)
        # Historical indicator values BEFORE the mutated bars must be bit-for-bit identical!
        self.assertAlmostEqual(float(ind1["ma20"].iloc[-10]), float(ind2["ma20"].iloc[-10]), places=8)
        self.assertAlmostEqual(float(ind1["kd_k"].iloc[-10]), float(ind2["kd_k"].iloc[-10]), places=8)
        self.assertAlmostEqual(float(ind1["rsi14"].iloc[-10]), float(ind2["rsi14"].iloc[-10]), places=8)

        st = fa.analyze_market_structure(ind1, hypothetical_close=float(ind1["high"].max()) + 5.0)
        self.assertIn(st["breakout_state"], ("BREAKOUT_CANDIDATE", "BREAKOUT_CONFIRMED"))
        with tempfile.TemporaryDirectory() as td:
            chart_info = fa.generate_annotated_chart(ind1, st, Path(td) / "test.png", title="Test Chart", hypothetical_close=st["evaluated_price"])
            self.assertGreater(chart_info["size_bytes"], 10000)
            self.assertEqual(len(chart_info["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
