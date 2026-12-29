"""MP-Gated Stock — Gate 0 Ridge IC Diagnostic (strictly PIT, dependence-aware).

Evaluates whether dynamic point-in-time stock relationship features (`C1`) add
incremental cross-sectional Rank IC over two predeclared baselines:
- `B0_own_tech`: own-stock causal technical features only
- `B1_own_plus_equal_peer`: `B0` + equal-weight peer features (target excluded)
- `C1_own_plus_rel_gated`: `B0` + dynamic 60d market-residual correlation & lead-lag peer features

Methodological safeguards:
- Execution-aligned target: forward 5-session `next_session_open` log return ln(O[t+6]/O[t+1]).
- Chronological split with `purge_gap = 5` sessions (zero target-label overlap).
- Feature standardization fit strictly on TRAIN partition only.
- Cross-sectional dependence-aware reporting: Newey-West (Bartlett, lag=5) HAC t-stats/95% CIs
  plus non-overlapping every-5th-day IC summary (never relies on naive i.i.d. t-stats alone).
- Explicitly marks 2026 snapshot window as `EXPLORATORY_DIAGNOSTIC` (NOT untouched holdout).
- NO GNN/DQN training. Keeps RI-001 & RI-002 OPEN.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from stock_relation_engine import MARKET_PROXY, load_snapshot


def _spearman_corr(x: np.ndarray, y: np.ndarray) -> float | None:
    mask = np.isfinite(x) & np.isfinite(y)
    if int(mask.sum()) < 5:
        return None
    xv = x[mask]
    yv = y[mask]
    if np.std(xv) < 1e-12 or np.std(yv) < 1e-12:
        return None
    rx = pd.Series(xv).rank(method="average").to_numpy(dtype=float)
    ry = pd.Series(yv).rank(method="average").to_numpy(dtype=float)
    c = float(np.corrcoef(rx, ry)[0, 1])
    return c if math.isfinite(c) else None


def newey_west_summary(series: list[float], max_lag: int = 5) -> dict[str, Any]:
    """Mean, Newey-West (Bartlett kernel) HAC SE, t-stat, and 95% CI."""
    arr = np.asarray([v for v in series if v is not None and math.isfinite(v)], dtype=float)
    n = len(arr)
    if n < 3:
        return {"n": n, "mean": None, "std": None, "naive_t": None, "nw_se": None, "nw_t": None, "nw_ci95": None}
    mean = float(np.mean(arr))
    std = float(np.std(arr, ddof=1))
    naive_se = std / math.sqrt(n) if n > 0 else 0.0
    naive_t = mean / naive_se if naive_se > 1e-12 else 0.0

    # Bartlett-weighted HAC variance estimator
    demeaned = arr - mean
    gamma0 = float(np.dot(demeaned, demeaned) / n)
    nw_var = gamma0
    lag_cap = min(max_lag, n - 1)
    for lag in range(1, lag_cap + 1):
        w = 1.0 - lag / float(lag_cap + 1)
        gamma_l = float(np.dot(demeaned[lag:], demeaned[:-lag]) / n)
        nw_var += 2.0 * w * gamma_l
    nw_var = max(nw_var, 1e-18)
    nw_se = math.sqrt(nw_var / n)
    nw_t = mean / nw_se if nw_se > 1e-12 else 0.0
    ci_low = mean - 1.96 * nw_se
    ci_high = mean + 1.96 * nw_se
    return {
        "n": n,
        "mean": round(mean, 6),
        "std": round(std, 6),
        "naive_t_ignore_autocorr": round(naive_t, 4),
        "nw_lag": lag_cap,
        "nw_se": round(nw_se, 6),
        "nw_t": round(nw_t, 4),
        "nw_ci95": [round(ci_low, 6), round(ci_high, 6)],
    }


def _fit_predict_ridge(X_tr: np.ndarray, y_tr: np.ndarray, X_ev: np.ndarray, alpha: float = 100.0) -> np.ndarray:
    """Closed-form Ridge regression with train-only standardization."""
    mu = np.nanmean(X_tr, axis=0)
    sd = np.nanstd(X_tr, axis=0)
    sd = np.where(sd < 1e-8, 1.0, sd)
    X_tr_s = (X_tr - mu) / sd
    X_ev_s = (X_ev - mu) / sd
    p = X_tr_s.shape[1]
    y_mu = float(np.mean(y_tr))
    A = X_tr_s.T @ X_tr_s + alpha * np.eye(p)
    b = X_tr_s.T @ (y_tr - y_mu)
    coef = np.linalg.solve(A, b)
    return y_mu + X_ev_s @ coef


def audit_pit_availability(bars_by_id: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """Honestly audit whether historical intraday PIT timestamps exist in the snapshot."""
    sample_cols = sorted(list(next(iter(bars_by_id.values())).columns))
    timestamp_cols = [c for c in sample_cols if any(k in c.lower() for k in ("time", "published", "ingested", "available"))]
    return {
        "columns": sample_cols,
        "has_historical_intraday_timestamp": bool(timestamp_cols),
        "timestamp_columns_found": timestamp_cols,
        "causal_guarantee_scope": "EOD_ONLY_FOR_NEXT_SESSION_OPEN" if not timestamp_cols else "TIMESTAMP_VERIFIED",
        "disclosure": (
            "Date-based truncation proves end-of-day causal alignment only (valid for next_session_open "
            "after 13:30 Asia/Taipei close). It does NOT prove historical intraday PIT availability."
        ),
    }


def build_panel_features(
    bars_by_id: dict[str, pd.DataFrame],
    proxy_id: str = MARKET_PROXY,
    rel_window: int = 60,
    horizon: int = 5,
) -> pd.DataFrame:
    """Build strictly causal daily panel features + forward next_session_open return target."""
    stocks = sorted([s for s in bars_by_id.keys() if s != proxy_id])
    close_map: dict[str, pd.Series] = {}
    open_map: dict[str, pd.Series] = {}
    for sid, df in bars_by_id.items():
        d = df.sort_values("date").drop_duplicates(subset=["date"], keep="last")
        idx = pd.Index(d["date"].astype(str), name="date")
        close_map[sid] = pd.Series(pd.to_numeric(d["close"], errors="coerce").to_numpy(dtype=float), index=idx)
        open_map[sid] = pd.Series(pd.to_numeric(d["open"], errors="coerce").to_numpy(dtype=float), index=idx)

    closes = pd.DataFrame(close_map).sort_index()
    opens = pd.DataFrame(open_map).sort_index()
    rets = np.log(closes / closes.shift(1))
    r_m = rets[proxy_id]

    r1 = rets
    r5 = np.log(closes / closes.shift(5))
    r20 = np.log(closes / closes.shift(20))
    vol20 = rets.rolling(20, min_periods=15).std()
    ma20 = closes.rolling(20, min_periods=15).mean()
    dist_ma20 = (closes / ma20) - 1.0
    above_ma20 = (closes > ma20).astype(float)

    # Forward executable return: enter at t+1 open, exit at t+1+horizon open
    fwd_ret = np.log(opens.shift(-(horizon + 1)) / opens.shift(-1))

    dates = list(closes.index)
    rows: list[dict[str, Any]] = []
    min_t = max(rel_window + 5, 25)
    for t_idx in range(min_t, len(dates)):
        dt = dates[t_idx]
        # Causal slice strictly <= t_idx
        win_slice = rets.iloc[t_idx - rel_window + 1 : t_idx + 1]
        rm_w = r_m.iloc[t_idx - rel_window + 1 : t_idx + 1].to_numpy(dtype=float)
        rm_valid = np.isfinite(rm_w)
        if int(rm_valid.sum()) < rel_window // 2:
            continue

        # Compute residual matrix inside window strictly causally
        R = win_slice[stocks].to_numpy(dtype=float)  # (W, N)
        # Center columns on valid proxy days
        Rm = rm_w[rm_valid]
        var_m = float(np.var(Rm))
        if var_m < 1e-12:
            continue
        rm_centered = Rm - float(np.mean(Rm))

        # Per-stock OLS residual on valid overlap (simple vectorized where finite)
        resid_mat = np.full_like(R, np.nan)
        for j in range(len(stocks)):
            col = R[:, j]
            ok = rm_valid & np.isfinite(col)
            if int(ok.sum()) < rel_window // 2:
                continue
            y = col[ok]
            m = rm_w[ok]
            vm = float(np.var(m))
            if vm < 1e-12:
                continue
            beta = float(np.cov(y, m, ddof=0)[0, 1] / vm)
            alpha = float(np.mean(y) - beta * np.mean(m))
            resid_mat[ok, j] = y - (alpha + beta * m)

        # Standardized residual correlation matrix (pairwise nan-safe via fill 0 on standardized z? Use pandas corr min_periods)
        res_df = pd.DataFrame(resid_mat, columns=stocks)
        res_corr = res_df.corr(min_periods=max(15, rel_window // 2)).to_numpy(dtype=float)
        r_cur_df = pd.DataFrame(R, columns=stocks)
        r_lag_df = r_cur_df.shift(1)

        # Pre-fetch current causal cross-section vectors
        v_r1 = r1.loc[dt, stocks].to_numpy(dtype=float)
        v_r5 = r5.loc[dt, stocks].to_numpy(dtype=float)
        v_r20 = r20.loc[dt, stocks].to_numpy(dtype=float)
        v_vol = vol20.loc[dt, stocks].to_numpy(dtype=float)
        v_dma = dist_ma20.loc[dt, stocks].to_numpy(dtype=float)
        v_ama = above_ma20.loc[dt, stocks].to_numpy(dtype=float)
        v_y = fwd_ret.loc[dt, stocks].to_numpy(dtype=float)

        # Compute peer lag->target correlation matrix (j leads i)
        # Fast standardized dot product over valid rows
        L_mat = r_lag_df.to_numpy(dtype=float)
        C_mat = r_cur_df.to_numpy(dtype=float)
        # Only compute per target i
        n_s = len(stocks)
        for i in range(n_s):
            y_val = v_y[i]
            if not (np.isfinite(y_val) and np.isfinite(v_r1[i]) and np.isfinite(v_r5[i]) and np.isfinite(v_r20[i]) and np.isfinite(v_vol[i]) and np.isfinite(v_dma[i])):
                continue
            peer_mask = np.ones(n_s, dtype=bool)
            peer_mask[i] = False  # strict target exclusion
            p_ok = peer_mask & np.isfinite(v_r1) & np.isfinite(v_r5) & np.isfinite(v_r20)
            if int(p_ok.sum()) < 5:
                continue

            # Equal-weight peer averages (strictly excluding target)
            eq_r1 = float(np.mean(v_r1[p_ok]))
            eq_r5 = float(np.mean(v_r5[p_ok]))
            eq_r20 = float(np.mean(v_r20[p_ok]))
            breadth_ma20 = float(np.nanmean(v_ama[p_ok]))

            # Dynamic residual-corr + positive 1-session lead-lag softmax weights
            rc_vec = np.where(np.isfinite(res_corr[i, :]), res_corr[i, :], 0.0)
            target_c = C_mat[:, i]
            net_ll = np.zeros(n_s, dtype=float)
            for j in np.where(p_ok)[0]:
                # corr(peer[t-1], target[t]) - corr(target[t-1], peer[t])
                ok1 = np.isfinite(L_mat[:, j]) & np.isfinite(target_c)
                ok2 = np.isfinite(L_mat[:, i]) & np.isfinite(C_mat[:, j])
                c1 = float(np.corrcoef(L_mat[ok1, j], target_c[ok1])[0, 1]) if int(ok1.sum()) >= 20 else 0.0
                c2 = float(np.corrcoef(L_mat[ok2, i], C_mat[ok2, j])[0, 1]) if int(ok2.sum()) >= 20 else 0.0
                if not math.isfinite(c1):
                    c1 = 0.0
                if not math.isfinite(c2):
                    c2 = 0.0
                net_ll[j] = c1 - c2

            logits = np.maximum(0.0, rc_vec[p_ok]) + 0.5 * np.maximum(0.0, net_ll[p_ok])
            logits = logits / 0.35
            logits = logits - np.max(logits)
            w_dyn = np.exp(logits)
            w_dyn = w_dyn / np.sum(w_dyn)

            # Separate pure positive lead-lag weights
            l_logits = np.maximum(0.0, net_ll[p_ok]) / 0.15
            l_logits = l_logits - np.max(l_logits)
            w_lead = np.exp(l_logits)
            w_lead = w_lead / np.sum(w_lead)

            rows.append({
                "date": dt,
                "stock_id": stocks[i],
                "y_fwd_5d_open": float(y_val),
                "r_1d": float(v_r1[i]),
                "r_5d": float(v_r5[i]),
                "r_20d": float(v_r20[i]),
                "vol_20d": float(v_vol[i]),
                "dist_ma20": float(v_dma[i]),
                "peer_eq_r1": eq_r1,
                "peer_eq_r5": eq_r5,
                "peer_eq_r20": eq_r20,
                "peer_breadth_ma20": breadth_ma20,
                "peer_dyn_r1": float(np.dot(w_dyn, v_r1[p_ok])),
                "peer_dyn_r5": float(np.dot(w_dyn, v_r5[p_ok])),
                "peer_dyn_r20": float(np.dot(w_dyn, v_r20[p_ok])),
                "peer_lead_r1": float(np.dot(w_lead, v_r1[p_ok])),
            })
    return pd.DataFrame(rows)


def run_gate0_ridge_diagnostic(
    snapshot_dir: Path,
    *,
    alpha: float = 100.0,
    horizon: int = 5,
    rel_window: int = 60,
    train_ratio: float = 0.5,
    purge_gap: int = 5,
) -> dict[str, Any]:
    bars, metadata, manifest = load_snapshot(snapshot_dir, verify_hashes=True)
    pit_audit = audit_pit_availability(bars)
    panel = build_panel_features(bars, proxy_id=MARKET_PROXY, rel_window=rel_window, horizon=horizon)

    dates = sorted(panel["date"].unique().tolist())
    n_dates = len(dates)
    split_idx = int(n_dates * train_ratio)
    train_dates = set(dates[:split_idx])
    eval_dates = sorted(dates[split_idx + purge_gap :])

    train_df = panel.loc[panel["date"].isin(train_dates)].reset_index(drop=True)
    eval_df = panel.loc[panel["date"].isin(eval_dates)].copy().reset_index(drop=True)

    feature_sets = {
        "B0_own_tech": ["r_1d", "r_5d", "r_20d", "vol_20d", "dist_ma20"],
        "B1_own_plus_equal_peer": ["r_1d", "r_5d", "r_20d", "vol_20d", "dist_ma20", "peer_eq_r1", "peer_eq_r5", "peer_eq_r20", "peer_breadth_ma20"],
        "C1_own_plus_rel_gated": ["r_1d", "r_5d", "r_20d", "vol_20d", "dist_ma20", "peer_dyn_r1", "peer_dyn_r5", "peer_dyn_r20", "peer_lead_r1", "peer_breadth_ma20"],
    }

    y_tr = train_df["y_fwd_5d_open"].to_numpy(dtype=float)
    daily_ic: dict[str, list[float]] = {k: [] for k in feature_sets}
    ic_dates: list[str] = []

    preds: dict[str, np.ndarray] = {}
    for name, cols in feature_sets.items():
        preds[name] = _fit_predict_ridge(train_df[cols].to_numpy(dtype=float), y_tr, eval_df[cols].to_numpy(dtype=float), alpha=alpha)
        eval_df[f"pred_{name}"] = preds[name]

    for dt, grp in eval_df.groupby("date", sort=True):
        y_d = grp["y_fwd_5d_open"].to_numpy(dtype=float)
        ics = {name: _spearman_corr(grp[f"pred_{name}"].to_numpy(dtype=float), y_d) for name in feature_sets}
        if all(v is not None for v in ics.values()):
            ic_dates.append(str(dt))
            for name in feature_sets:
                daily_ic[name].append(float(ics[name]))  # type: ignore[arg-type]

    results = {}
    for name in feature_sets:
        s_all = daily_ic[name]
        s_nonov = s_all[::horizon]
        results[name] = {
            "all_days_nw": newey_west_summary(s_all, max_lag=horizon),
            "non_overlapping_every_h": newey_west_summary(s_nonov, max_lag=1),
        }

    diff_c1_b0 = [a - b for a, b in zip(daily_ic["C1_own_plus_rel_gated"], daily_ic["B0_own_tech"])]
    diff_c1_b1 = [a - b for a, b in zip(daily_ic["C1_own_plus_rel_gated"], daily_ic["B1_own_plus_equal_peer"])]
    nw_c1_b0 = newey_west_summary(diff_c1_b0, max_lag=horizon)
    nw_c1_b1 = newey_west_summary(diff_c1_b1, max_lag=horizon)

    pass_b0 = bool(nw_c1_b0["nw_ci95"] and nw_c1_b0["nw_ci95"][0] > 0.0)
    pass_b1 = bool(nw_c1_b1["nw_ci95"] and nw_c1_b1["nw_ci95"][0] > 0.0)
    verdict = "PASS_TO_PHASE2" if (pass_b0 and pass_b1) else "FAIL_OR_INCONCLUSIVE_DO_NOT_PROMOTE_GNN"

    return {
        "protocol_id": "mp-gated-stock-gate0-ridge-ic-v1",
        "data_hygiene_label": "EXPLORATORY_DIAGNOSTIC_NOT_UNTOUCHED_HOLDOUT",
        "pit_audit": pit_audit,
        "action_space_note": "Target-position semantics {CASH, LONG}: HOLD is identical to repeating current state; no action expansion in v1.",
        "split": {
            "train_dates_count": len(train_dates),
            "train_range": [min(train_dates), max(train_dates)],
            "purge_gap_sessions": purge_gap,
            "eval_dates_count": len(ic_dates),
            "eval_range": [ic_dates[0], ic_dates[-1]] if ic_dates else [],
            "n_train_rows": int(len(train_df)),
            "n_eval_rows": int(len(eval_df)),
        },
        "params": {"alpha": alpha, "horizon_sessions": horizon, "rel_window": rel_window, "market_proxy": MARKET_PROXY},
        "model_ic": results,
        "paired_deltas": {
            "C1_minus_B0": nw_c1_b0,
            "C1_minus_B1": nw_c1_b1,
        },
        "verdict": verdict,
        "disclosure": {
            "gnn_trained": False,
            "dqn_retrained": False,
            "ri_001": "OPEN",
            "ri_002": "OPEN",
            "snapshot_manifest_sha256": hashlib.sha256((snapshot_dir / "manifest.json").read_bytes()).hexdigest(),
        },
    }


def main() -> None:
    repo = Path("/home/augustine/DuoAI-mp-gated-stock")
    out_dir = repo / "reports" / "mp_gated_stock_gate0"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = run_gate0_ridge_diagnostic(repo / "data" / "mp_gated_stock_snapshot")
    out_json = out_dir / "gate0_ridge_ic_report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"REPORT_SHA256={hashlib.sha256(out_json.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
