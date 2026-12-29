"""End-to-end isolated acceptance tests: OpenBot + LUNA sharing DuoAI financial capability."""
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import financial_analysis as fa
import shared_memory14 as sm


class TestFinancialIntegration(unittest.TestCase):
    def test_shared_core_entrypoint_dedup_teaching_and_memory_sharing(self):
        fa._ANALYSIS_CACHE.clear()
        with tempfile.TemporaryDirectory() as td:
            chart_path = Path(td) / "3017.png"
            # Simulated OpenBot request calling the single DuoAI Core capability
            r_openbot = fa.analyze_stock_on_demand(
                "3017",
                hypothetical_close=2505.0,
                chart_out_path=chart_path,
                use_cache=True,
            )
            # Simulated LUNA gateway forwarding the equivalent request (zero Discord math!)
            r_luna = fa.analyze_stock_on_demand(
                "3017",
                hypothetical_close=2505.0,
                chart_out_path=chart_path,
                use_cache=True,
            )
            self.assertFalse(r_openbot["cache_hit"])
            self.assertTrue(r_luna["cache_hit"])
            self.assertEqual(r_openbot["chart"]["sha256"], r_luna["chart"]["sha256"])

            # Verify freshness vs executed trade distinction
            intr = r_openbot["intraday"]
            if intr.get("available"):
                self.assertIn("quote_fresh", intr)
                self.assertIn("last_trade_available", intr)
                if intr.get("last_price") is None:
                    self.assertFalse(intr["last_trade_available"])
                    self.assertFalse(intr["last_price_confirmed"])

            # Verify multi-timeframe S/R zones
            zones = r_openbot["structure"]["zones_by_timeframe"]
            for k in ("short_term_20d", "medium_term_60d", "long_term_120d"):
                self.assertIn(k, zones)
                self.assertIn("resistance_source_date", zones[k])
                self.assertIn("support_source_date", zones[k])

            # Verify scenario-matched history does NOT misapply 20-day breakout stats
            smh = r_openbot["scenario_matched_history"]
            if r_openbot["structure"]["breakout_state"] == "BELOW_RESISTANCE":
                self.assertNotIn("BREAKOUT", smh["matched_scenario"])
                self.assertIn("NOT", smh.get("note", "").upper())

            # Verify all 6 required pedagogical fields exist
            t = r_openbot["teaching"]
            for field in (
                "current_trend",
                "price_level_derivation",
                "why_support_or_resistance",
                "breakout_confirm_or_invalidate",
                "volume_price_interaction",
                "additional_observations_needed",
            ):
                self.assertTrue(t.get(field), f"missing teaching field: {field}")

            # Verify shared learning memory between OpenBot and LUNA
            v = sm.Vault(Path(td) / "vault")
            proj = "fin-learning-3017"
            note = f"Studied TWSE:3017 ({r_openbot['structure']['breakout_state']}, chart_sha={r_openbot['chart']['sha256'][:12]})."
            v.save(proj, note, kind="progress")
            hits = v.search(proj, "TWSE:3017", include_personal=False)
            self.assertTrue(hits)
            self.assertIn("TWSE:3017", hits[0]["text"])

            # Print summary for acceptance evidence
            print("\nINTEGRATION_EVIDENCE:", json.dumps({
                "stock_id": r_openbot["stock_id"],
                "history_rows": r_openbot["history_rows"],
                "breakout_state": r_openbot["structure"]["breakout_state"],
                "matched_scenario": smh["matched_scenario"],
                "matched_sample_count": smh["sample_count"],
                "insufficient_samples": smh["insufficient_samples"],
                "quote_fresh": intr.get("quote_fresh"),
                "last_trade_available": intr.get("last_trade_available"),
                "chart_sha256": r_openbot["chart"]["sha256"],
                "luna_cache_hit": r_luna["cache_hit"],
                "zones_timeframes": sorted(zones.keys()),
            }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    unittest.main()
