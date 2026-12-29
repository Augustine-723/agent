"""Unit tests for Gate 0 Ridge IC diagnostic."""
from __future__ import annotations

import unittest
import numpy as np

from gate0_ridge_ic import newey_west_summary, _fit_predict_ridge, _spearman_corr


class TestGate0RidgeIC(unittest.TestCase):
    def test_newey_west_reduces_t_stat_under_positive_autocorr(self):
        rng = np.random.default_rng(123)
        e = rng.normal(0.0, 1.0, size=200)
        x = np.zeros(200)
        for t in range(1, 200):
            x[t] = 0.7 * x[t - 1] + e[t]
        x = x + 0.35
        res = newey_west_summary(x.tolist(), max_lag=5)
        self.assertGreater(abs(res["naive_t_ignore_autocorr"]), abs(res["nw_t"]))

    def test_ridge_fit_predict_shapes_and_no_nan(self):
        rng = np.random.default_rng(7)
        X_tr = rng.normal(size=(80, 4))
        y_tr = X_tr @ np.array([0.5, -0.3, 0.2, 0.0]) + rng.normal(scale=0.1, size=80)
        X_ev = rng.normal(size=(20, 4))
        pred = _fit_predict_ridge(X_tr, y_tr, X_ev, alpha=1.0)
        self.assertEqual(pred.shape, (20,))
        self.assertTrue(np.all(np.isfinite(pred)))
        ic = _spearman_corr(pred, X_ev @ np.array([0.5, -0.3, 0.2, 0.0]))
        self.assertGreater(ic, 0.9)


if __name__ == "__main__":
    unittest.main()
