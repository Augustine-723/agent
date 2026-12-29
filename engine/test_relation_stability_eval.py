"""Unit and regression tests for MP-Gated Stock Phase 2 PIT Rolling Stability Evaluator."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from relation_stability_eval import (
    DEFAULT_SNAPSHOT_DIR,
    evaluate_target_stability,
    evaluate_universe_stability,
    run_snapshot_evaluation,
    select_non_overlapping_cutoffs,
    spearman_rank_corr,
    write_stability_markdown,
)
from stock_relation_engine import compute_stock_relations, load_snapshot


def _make_multi_regime_bars(
    seed: int = 123,
    n_days: int = 280,
    flip_midway: bool = False,
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, str]]]:
    """Build synthetic 10-stock + 0050 daily bars spanning >=4 non-overlapping 60d windows."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n_days).strftime("%Y-%m-%d").tolist()

    market_r = rng.normal(0.0003, 0.011, size=n_days)
    sector_f = rng.normal(0.0, 0.014, size=n_days)

    # Target T0 loads strongly on sector_f
    t0_r = 0.85 * market_r + 1.00 * sector_f + rng.normal(0.0, 0.005, size=n_days)

    # Graded loadings on sector_f for peers P1..P9 so residual peer ordering is strictly structured
    base_loadings = {
        "P1": 0.95,
        "P2": 0.80,
        "P3": 0.65,
        "P4": 0.50,
        "P5": 0.35,
        "P6": 0.10,
        "P7": -0.05,
        "P8": -0.20,
        "P9": -0.35,
    }

    def _to_df(sid: str, rets: np.ndarray, turn_base: float) -> pd.DataFrame:
        closes = 100.0 * np.exp(np.cumsum(rets))
        return pd.DataFrame({
            "date": dates,
            "stock_id": sid,
            "open": closes * 0.999,
            "high": closes * 1.008,
            "low": closes * 0.992,
            "close": closes,
            "volume": 1_000_000.0,
            "turnover_value": turn_base * (1.0 + rng.uniform(-0.08, 0.08, size=n_days)),
        })

    bars: dict[str, pd.DataFrame] = {
        "0050": _to_df("0050", market_r, 6e9),
        "T0": _to_df("T0", t0_r, 3e9),
    }
    meta: dict[str, dict[str, str]] = {
        "0050": {"stock_id": "0050", "stock_name": "Proxy", "industry_category": "ETF", "thematic_group": "市場代理ETF"},
        "T0": {"stock_id": "T0", "stock_name": "Target", "industry_category": "Semi", "thematic_group": "半導體"},
    }

    mid = n_days // 2
    for idx, (pid, load) in enumerate(base_loadings.items(), start=1):
        load_vec = np.full(n_days, load, dtype=float)
        if flip_midway:
            # Invert peer loadings in second half to simulate regime breakdown
            load_vec[mid:] = -load
        r = (0.7 + 0.02 * idx) * market_r + load_vec * sector_f + rng.normal(0.0, 0.006, size=n_days)
        bars[pid] = _to_df(pid, r, 1e9 * (1.0 + 0.1 * idx))
        meta[pid] = {
            "stock_id": pid,
            "stock_name": f"Peer{idx}",
            "industry_category": "Semi" if idx <= 5 else "Other",
            "thematic_group": "半導體" if idx <= 5 else "其他",
        }
    return bars, meta


class TestRelationStabilityEval(unittest.TestCase):
    def test_spearman_rank_corr_exact_and_ties(self):
        self.assertEqual(spearman_rank_corr([1.0, 2.0, 3.0, 4.0, 5.0], [10.0, 20.0, 30.0, 40.0, 50.0]), 1.0)
        self.assertEqual(spearman_rank_corr([1.0, 2.0, 3.0, 4.0, 5.0], [50.0, 40.0, 30.0, 20.0, 10.0]), -1.0)
        # Tied values handled via average ranks without raising
        c_tied = spearman_rank_corr([1.0, 1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 2.0, 3.0, 5.0])
        self.assertIsNotNone(c_tied)
        self.assertGreater(c_tied, 0.9)
        # Constant vector or too-short vector returns None
        self.assertIsNone(spearman_rank_corr([1.0, 1.0, 1.0, 1.0], [1.0, 2.0, 3.0, 4.0]))
        self.assertIsNone(spearman_rank_corr([1.0, 2.0], [2.0, 3.0], min_len=3))

    def test_exact_parity_with_stock_relation_engine(self):
        """Fast PIT residual extractor must match `compute_stock_relations` to 6 decimal places."""
        bars, meta, _ = load_snapshot(DEFAULT_SNAPSHOT_DIR, verify_hashes=True)
        cutoffs = select_non_overlapping_cutoffs(bars, proxy_id="0050", window=60, min_cutoffs=4)
        latest_cutoff = cutoffs[-1]

        ref = compute_stock_relations(
            bars, meta, cutoff_date=latest_cutoff, target_id="2330", proxy_id="0050", windows=(60,)
        )
        ref_top5 = [
            (r["peer_id"], r["residual_corr_60d"], r["confidence"])
            for r in ref["top_residual_peers"][:5]
        ]

        stab = evaluate_target_stability(
            bars, meta, target_id="2330", cutoffs=cutoffs, proxy_id="0050", window=60, top_k=5
        )
        got_top5 = [
            (p["peer_id"], p["residual_corr"], p["confidence"])
            for p in stab["snapshots"][-1]["top_k_residual_peers"]
        ]
        self.assertEqual(got_top5, ref_top5)

    def test_non_overlapping_cutoff_selection_and_validation(self):
        bars, meta = _make_multi_regime_bars(n_days=280)
        cutoffs = select_non_overlapping_cutoffs(bars, proxy_id="0050", window=60, min_cutoffs=4)
        self.assertGreaterEqual(len(cutoffs), 4)
        self.assertEqual(cutoffs, sorted(cutoffs))

        # Overlapping cutoffs must be rejected
        dates = bars["0050"]["date"].tolist()
        overlapping = [dates[90], dates[120], dates[180], dates[240]]
        with self.assertRaises(ValueError):
            evaluate_target_stability(bars, meta, target_id="T0", cutoffs=overlapping, window=60, top_k=5)

        # Fewer than 4 cutoffs must be rejected under default min_cutoffs=4
        with self.assertRaises(ValueError):
            evaluate_target_stability(bars, meta, target_id="T0", cutoffs=cutoffs[:3], window=60, top_k=5)

    def test_zero_lookahead_bias_multi_cutoff(self):
        bars, meta = _make_multi_regime_bars(seed=42, n_days=280)
        cutoffs = select_non_overlapping_cutoffs(bars, proxy_id="0050", window=60, min_cutoffs=4)
        pivot_cutoff = cutoffs[1]

        base = evaluate_target_stability(
            bars, meta, target_id="T0", cutoffs=cutoffs, proxy_id="0050", window=60, top_k=5
        )

        # Violently mutate all future rows strictly after cutoffs[1]
        mutated: dict[str, pd.DataFrame] = {}
        for sid, df in bars.items():
            m = df.copy()
            mask = m["date"] > pivot_cutoff
            m.loc[mask, "close"] = m.loc[mask, "close"] * 12.5
            m.loc[mask, "turnover_value"] = m.loc[mask, "turnover_value"] * 40.0
            mutated[sid] = m

        altered = evaluate_target_stability(
            mutated, meta, target_id="T0", cutoffs=cutoffs, proxy_id="0050", window=60, top_k=5
        )

        # Cutoffs 0 and 1 and transition 0->1 MUST be bit-for-bit identical
        self.assertEqual(base["snapshots"][0], altered["snapshots"][0])
        self.assertEqual(base["snapshots"][1], altered["snapshots"][1])
        self.assertEqual(base["transitions"][0], altered["transitions"][0])

    def test_target_and_proxy_strictly_excluded(self):
        bars, meta = _make_multi_regime_bars(seed=7, n_days=280)
        rep = evaluate_target_stability(
            bars, meta, target_id="T0", proxy_id="0050", window=60, top_k=5
        )
        self.assertTrue(rep["target_excluded_verified"])
        self.assertTrue(rep["proxy_excluded_verified"])
        self.assertTrue(rep["window_overlap_verified"])
        for snap in rep["snapshots"]:
            peer_ids = [p["peer_id"] for p in snap["top_k_residual_peers"]]
            self.assertNotIn("T0", peer_ids)
            self.assertNotIn("0050", peer_ids)
            self.assertEqual(len(peer_ids), 5)

        with self.assertRaises(ValueError):
            evaluate_target_stability(bars, meta, target_id="0050", proxy_id="0050")

    def test_stable_vs_flipped_regime_stability(self):
        bars_stable, meta_stable = _make_multi_regime_bars(seed=99, n_days=280, flip_midway=False)
        bars_flip, meta_flip = _make_multi_regime_bars(seed=99, n_days=280, flip_midway=True)

        rep_stable = evaluate_target_stability(
            bars_stable, meta_stable, target_id="T0", proxy_id="0050", window=60, top_k=5
        )
        rep_flip = evaluate_target_stability(
            bars_flip, meta_flip, target_id="T0", proxy_id="0050", window=60, top_k=5
        )

        # Stable factor structure preserves top-5 peers and high full-peer Spearman
        self.assertGreater(rep_stable["summary"]["full_peer_spearman"]["mean"], 0.85)
        self.assertGreaterEqual(rep_stable["summary"]["top_k_jaccard"]["mean"], 0.80)
        self.assertGreater(rep_stable["summary"]["top_k_spearman"]["mean"], 0.60)

        # Regime flip causes sharp drop in stability across the flip transition
        self.assertLess(
            rep_flip["summary"]["full_peer_spearman"]["min"],
            rep_stable["summary"]["full_peer_spearman"]["min"],
        )
        self.assertLess(
            rep_flip["summary"]["top_k_jaccard"]["mean"],
            rep_stable["summary"]["top_k_jaccard"]["mean"],
        )

    def test_real_snapshot_multi_cutoff_and_reports(self):
        self.assertTrue(DEFAULT_SNAPSHOT_DIR.exists(), f"Missing snapshot dir: {DEFAULT_SNAPSHOT_DIR}")
        with tempfile.TemporaryDirectory() as tmpdir:
            out_json = Path(tmpdir) / "stability.json"
            out_md = Path(tmpdir) / "stability.md"
            rep = run_snapshot_evaluation(
                snapshot_dir=DEFAULT_SNAPSHOT_DIR,
                window=60,
                top_k=5,
                min_cutoffs=4,
                verify_hashes=True,
                out_json=out_json,
                out_md=out_md,
            )

            # Structural & PIT invariants
            self.assertEqual(rep["n_targets"], 30)
            self.assertGreaterEqual(rep["n_cutoffs"], 4)
            self.assertTrue(rep["window_overlap_verified"])
            self.assertTrue(rep["target_excluded_verified"])
            self.assertTrue(rep["proxy_excluded_verified"])
            self.assertNotIn("0050", rep["per_target"])

            # Verify strict non-overlap of reported cutoff windows
            cw = rep["cutoff_windows"]
            for prev_w, next_w in zip(cw, cw[1:]):
                self.assertGreater(next_w["window_start_date"], prev_w["window_end_date"])

            # Verify target excluded in every real target snapshot
            for tid, tres in rep["per_target"].items():
                self.assertEqual(tres["n_cutoffs"], rep["n_cutoffs"])
                for snap in tres["snapshots"]:
                    pids = [p["peer_id"] for p in snap["top_k_residual_peers"]]
                    self.assertEqual(len(pids), 5)
                    self.assertNotIn(tid, pids)
                    self.assertNotIn("0050", pids)

            # Bounds check on summary statistics
            us = rep["universe_summary"]
            self.assertGreater(us["top_k_spearman"]["count"], 0)
            self.assertGreaterEqual(us["top_k_spearman"]["mean"], -1.0)
            self.assertLessEqual(us["top_k_spearman"]["mean"], 1.0)
            self.assertGreaterEqual(us["full_peer_spearman"]["mean"], -1.0)
            self.assertLessEqual(us["full_peer_spearman"]["mean"], 1.0)
            self.assertGreaterEqual(us["top_k_jaccard"]["mean"], 0.0)
            self.assertLessEqual(us["top_k_jaccard"]["mean"], 1.0)

            # Research boundaries unchanged
            self.assertFalse(rep["disclosure"]["gnn_trained"])
            self.assertFalse(rep["disclosure"]["dqn_retrained"])
            self.assertEqual(rep["disclosure"]["ri_001"], "OPEN")
            self.assertEqual(rep["disclosure"]["ri_002"], "OPEN")

            # Report outputs valid & hashed
            self.assertTrue(out_json.exists())
            self.assertTrue(out_md.exists())
            self.assertEqual(len(rep["out_json_sha256"]), 64)
            self.assertEqual(len(rep["out_md_sha256"]), 64)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["n_targets"], 30)
            md_text = out_md.read_text(encoding="utf-8")
            self.assertIn("Top-5 Anchor Spearman", md_text)
            self.assertIn("RI-001=OPEN", md_text)

            # Direct write_stability_markdown smoke check
            out_md2 = Path(tmpdir) / "stability2.md"
            write_stability_markdown(rep, out_md2)
            self.assertEqual(out_md2.read_text(encoding="utf-8"), md_text)


if __name__ == "__main__":
    unittest.main()
