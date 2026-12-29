"""MP-Gated Stock — Point-in-Time Rolling Correlation Stability & Multi-Cutoff Evaluator (Phase 2).

Evaluates rolling rank-stability (Spearman) and set-overlap stability of top-K
market-residual peers across >=4 strictly non-overlapping Point-in-Time (PIT)
cutoffs using the exact causal definitions of `engine/stock_relation_engine.py`
and `data/mp_gated_stock_snapshot/`.

Design invariants (see DATA_CONTRACT.md, RELATION_ENGINE_SPEC.md, MP_GATED_STOCK_PLAN.md):
- Zero look-ahead bias: every cutoff computation strictly slices `date <= cutoff_date`.
- Strictly non-overlapping windows: consecutive PIT cutoffs are validated so that
  the return window of cutoff `k+1` starts strictly after the return window of cutoff `k`.
- Zero target leakage: `target_id` and `proxy_id` (`0050`) are strictly excluded from
  peer rankings, top-K sets, and stability statistics.
- Research boundaries preserved: no GNN training, no DQN retraining, RI-001/RI-002 OPEN.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:
    from stock_relation_engine import (
        MARKET_PROXY,
        load_snapshot,
        sha256_file,
    )
except ImportError:  # pragma: no cover - package-qualified import fallback
    from engine.stock_relation_engine import (
        MARKET_PROXY,
        load_snapshot,
        sha256_file,
    )


DEFAULT_SNAPSHOT_DIR = Path(__file__).resolve().parent.parent / "data" / "mp_gated_stock_snapshot"


def spearman_rank_corr(
    x: list[float] | np.ndarray,
    y: list[float] | np.ndarray,
    min_len: int = 3,
) -> float | None:
    """Compute exact tie-aware Spearman rank correlation without SciPy dependency."""
    if len(x) != len(y):
        raise ValueError(f"Length mismatch for Spearman correlation: {len(x)} vs {len(y)}")
    pairs = [
        (float(a), float(b))
        for a, b in zip(x, y)
        if a is not None and b is not None and math.isfinite(float(a)) and math.isfinite(float(b))
    ]
    if len(pairs) < min_len:
        return None
    xv = np.array([p[0] for p in pairs], dtype=float)
    yv = np.array([p[1] for p in pairs], dtype=float)
    rx = pd.Series(xv).rank(method="average").to_numpy(dtype=float)
    ry = pd.Series(yv).rank(method="average").to_numpy(dtype=float)
    if float(np.std(rx)) < 1e-12 or float(np.std(ry)) < 1e-12:
        return None
    corr = float(np.corrcoef(rx, ry)[0, 1])
    if not math.isfinite(corr):
        return None
    corr = max(-1.0, min(1.0, corr))
    return round(corr, 6)


def _calendar_dates(bars_by_id: dict[str, pd.DataFrame], cutoff_date: str | None = None) -> list[str]:
    date_set: set[str] = set()
    for df in bars_by_id.values():
        if "date" not in df.columns or df.empty:
            continue
        col = df["date"].astype(str).str.slice(0, 10)
        if cutoff_date is not None:
            col = col.loc[col <= cutoff_date]
        date_set.update(col.tolist())
    return sorted(date_set)


def select_non_overlapping_cutoffs(
    bars_by_id: dict[str, pd.DataFrame],
    proxy_id: str = MARKET_PROXY,
    window: int = 60,
    min_cutoffs: int = 4,
    max_cutoffs: int | None = None,
) -> list[str]:
    """Select chronological PIT cutoffs whose `window`-session return slices do not overlap.

    Row index 0 in a price series has an undefined first log return, so a full `window`-session
    return slice ending at index `idx` covers return indices `[idx - window + 1, ..., idx]`
    and requires `idx >= window`. Anchoring at the latest available session ensures all
    selected windows are strictly disjoint (`next_start > prev_end`).
    """
    if window < 5:
        raise ValueError(f"window must be >= 5, got {window}")
    if min_cutoffs < 2:
        raise ValueError(f"min_cutoffs must be >= 2, got {min_cutoffs}")
    if proxy_id not in bars_by_id:
        raise KeyError(f"proxy_id '{proxy_id}' not in bars_by_id")

    dates = _calendar_dates(bars_by_id)
    n_dates = len(dates)
    min_required = min_cutoffs * window + 1
    if n_dates < min_required:
        raise ValueError(
            f"Insufficient trading sessions ({n_dates}) for {min_cutoffs} non-overlapping "
            f"{window}d return windows (need at least {min_required} sessions)."
        )

    indices: list[int] = []
    idx = n_dates - 1
    while idx >= window:
        indices.append(idx)
        if max_cutoffs is not None and len(indices) >= max_cutoffs:
            break
        idx -= window
    indices.reverse()

    if len(indices) < min_cutoffs:
        raise ValueError(
            f"Could only form {len(indices)} non-overlapping {window}d cutoffs; need >= {min_cutoffs}."
        )
    return [dates[i] for i in indices]


def _validate_non_overlapping_cutoffs(
    bars_by_id: dict[str, pd.DataFrame],
    cutoffs: list[str],
    window: int,
    min_cutoffs: int,
) -> list[dict[str, Any]]:
    if len(cutoffs) < min_cutoffs:
        raise ValueError(f"Expected at least {min_cutoffs} cutoffs, got {len(cutoffs)}")
    norm_cutoffs = [str(c)[:10] for c in cutoffs]
    for a, b in zip(norm_cutoffs, norm_cutoffs[1:]):
        if not (a < b):
            raise ValueError(f"Cutoffs must be strictly increasing: '{a}' >= '{b}'")

    window_bounds: list[dict[str, Any]] = []
    for c in norm_cutoffs:
        pit_dates = _calendar_dates(bars_by_id, cutoff_date=c)
        if len(pit_dates) < window + 1:
            raise ValueError(
                f"Cutoff {c} has only {len(pit_dates)} sessions (need >= {window + 1} for full {window}d returns)."
            )
        tail = pit_dates[-window:]
        window_bounds.append({
            "cutoff_date": c,
            "window_start_date": tail[0],
            "window_end_date": tail[-1],
            "window_sessions": len(tail),
        })

    for prev_b, next_b in zip(window_bounds, window_bounds[1:]):
        if next_b["window_start_date"] <= prev_b["window_end_date"]:
            raise ValueError(
                f"Overlapping {window}d return windows detected between cutoffs "
                f"{prev_b['cutoff_date']} (ends {prev_b['window_end_date']}) and "
                f"{next_b['cutoff_date']} (starts {next_b['window_start_date']})."
            )
    return window_bounds


def _safe_summary(values: list[float | None]) -> dict[str, float | int | None]:
    valid = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not valid:
        return {"count": 0, "mean": None, "median": None, "min": None, "max": None, "std": None}
    arr = np.array(valid, dtype=float)
    return {
        "count": int(len(valid)),
        "mean": round(float(np.mean(arr)), 6),
        "median": round(float(np.median(arr)), 6),
        "min": round(float(np.min(arr)), 6),
        "max": round(float(np.max(arr)), 6),
        "std": round(float(np.std(arr, ddof=0)), 6),
    }


def _compute_pit_residual_cutoff_state(
    bars_by_id: dict[str, pd.DataFrame],
    cutoff_date: str,
    proxy_id: str,
    window: int,
) -> dict[str, Any]:
    """Compute strictly PIT (`date <= cutoff_date`) market-residual vectors for all symbols once.

    Matches `engine/stock_relation_engine.compute_stock_relations` OLS residualization and
    pairwise correlation conventions exactly (outer date index, no forward-fill, `ddof=0` OLS,
    `min_overlap = max(5, min(10, window // 3))`).
    """
    cutoff_str = str(cutoff_date)[:10]
    if proxy_id not in bars_by_id:
        raise KeyError(f"proxy_id '{proxy_id}' not in bars_by_id")

    # 1. Strict PIT slice BEFORE any derived calculation
    close_series: dict[str, pd.Series] = {}
    for sid, df in bars_by_id.items():
        sub = df.loc[df["date"] <= cutoff_str].sort_values("date").drop_duplicates(subset=["date"], keep="last")
        if sub.empty:
            continue
        idx = pd.Index(sub["date"].astype(str), name="date")
        c = pd.Series(pd.to_numeric(sub["close"], errors="coerce").to_numpy(dtype=float), index=idx)
        close_series[sid] = c.where(c > 0)

    if proxy_id not in close_series:
        raise ValueError(f"No PIT bars available <= {cutoff_str} for proxy '{proxy_id}'")

    closes_df = pd.DataFrame(close_series).sort_index()
    returns_df = np.log(closes_df / closes_df.shift(1))
    tail_dates = returns_df.index[-window:]
    tail_ret = returns_df.loc[tail_dates]
    rm_arr = tail_ret[proxy_id].to_numpy(dtype=float)
    rm_valid = np.isfinite(rm_arr)

    min_overlap = max(5, min(10, window // 3))
    stock_ids = sorted([sid for sid in tail_ret.columns if sid != proxy_id])
    n_tail = len(tail_dates)

    # 2. Compute OLS market-residual vector once per stock at this cutoff
    resid_by_id: dict[str, np.ndarray] = {}
    ret_by_id: dict[str, np.ndarray] = {}
    beta_by_id: dict[str, float | None] = {}

    for sid in stock_ids:
        ry = tail_ret[sid].to_numpy(dtype=float)
        ret_by_id[sid] = ry
        mask = np.isfinite(ry) & rm_valid
        n_ov = int(np.sum(mask))
        res_vec = np.full(n_tail, np.nan, dtype=float)
        beta_val: float | None = None
        if n_ov >= min_overlap:
            yv = ry[mask]
            mv = rm_arr[mask]
            var_m = float(np.var(mv))
            if var_m >= 1e-12:
                beta = float(np.cov(yv, mv, ddof=0)[0, 1] / var_m)
                alpha = float(np.mean(yv) - beta * np.mean(mv))
                res_vec[mask] = yv - (alpha + beta * mv)
                beta_val = round(beta, 6)
        resid_by_id[sid] = res_vec
        beta_by_id[sid] = beta_val

    return {
        "cutoff_date": cutoff_str,
        "latest_available_date": str(returns_df.index[-1]),
        "window_start_date": str(tail_dates[0]),
        "window_end_date": str(tail_dates[-1]),
        "window": window,
        "min_overlap": min_overlap,
        "stock_ids": stock_ids,
        "resid_by_id": resid_by_id,
        "ret_by_id": ret_by_id,
        "beta_by_id": beta_by_id,
    }


def _safe_pair_corr_arrays(x: np.ndarray, y: np.ndarray, min_overlap: int) -> tuple[float | None, int]:
    mask = np.isfinite(x) & np.isfinite(y)
    n_ov = int(np.sum(mask))
    if n_ov < min_overlap:
        return None, n_ov
    xv = x[mask]
    yv = y[mask]
    if float(np.std(xv)) < 1e-12 or float(np.std(yv)) < 1e-12:
        return None, n_ov
    c = float(np.corrcoef(xv, yv)[0, 1])
    if not math.isfinite(c):
        return None, n_ov
    return round(c, 6), n_ov


def _rank_peers_from_cutoff_state(
    state: dict[str, Any],
    metadata: dict[str, dict[str, Any]],
    target_id: str,
    proxy_id: str,
) -> list[dict[str, Any]]:
    if target_id not in state["resid_by_id"]:
        raise ValueError(f"No PIT bars available <= {state['cutoff_date']} for target '{target_id}'")

    window = state["window"]
    min_overlap = state["min_overlap"]
    t_res = state["resid_by_id"][target_id]
    t_ret = state["ret_by_id"][target_id]

    ranked: list[dict[str, Any]] = []
    for pid in state["stock_ids"]:
        if pid == target_id or pid == proxy_id:
            continue
        res_corr, n_res_ov = _safe_pair_corr_arrays(t_res, state["resid_by_id"][pid], min_overlap)
        if res_corr is None or not math.isfinite(res_corr):
            continue
        ret_corr, _ = _safe_pair_corr_arrays(t_ret, state["ret_by_id"][pid], min_overlap)
        p_meta = metadata.get(pid, {"stock_id": pid, "stock_name": pid, "industry_category": "unknown"})
        ranked.append({
            "peer_id": pid,
            "peer_name": p_meta.get("stock_name", pid),
            "industry_category": p_meta.get("industry_category", "unknown"),
            "thematic_group": p_meta.get("thematic_group", "其他"),
            "residual_corr": res_corr,
            "return_corr": ret_corr,
            "confidence": round(min(1.0, n_res_ov / float(window)), 4),
            "n_overlap_days": n_res_ov,
        })

    # Assert strict target and proxy exclusion
    for item in ranked:
        if item["peer_id"] == target_id or item["peer_id"] == proxy_id:
            raise AssertionError(f"Leakage detected: forbidden symbol '{item['peer_id']}' in ranked peers")

    ranked.sort(key=lambda item: (-item["residual_corr"], item["peer_id"]))
    return ranked


def _evaluate_target_from_states(
    states: list[dict[str, Any]],
    bounds: list[dict[str, Any]],
    metadata: dict[str, dict[str, Any]],
    target_id: str,
    proxy_id: str,
    window: int,
    top_k: int,
) -> dict[str, Any]:
    snapshots: list[dict[str, Any]] = []
    peer_maps: list[dict[str, float]] = []
    top_k_lists: list[list[str]] = []
    peer_appearances: Counter[str] = Counter()

    for state, b in zip(states, bounds):
        ranked = _rank_peers_from_cutoff_state(state, metadata, target_id=target_id, proxy_id=proxy_id)
        top_peers = ranked[:top_k]
        top_ids = [p["peer_id"] for p in top_peers]
        assert target_id not in top_ids and proxy_id not in top_ids

        peer_appearances.update(top_ids)
        peer_maps.append({p["peer_id"]: p["residual_corr"] for p in ranked})
        top_k_lists.append(top_ids)
        snapshots.append({
            "cutoff_date": b["cutoff_date"],
            "latest_available_date": state["latest_available_date"],
            "window_start_date": b["window_start_date"],
            "window_end_date": b["window_end_date"],
            "n_valid_peers": len(ranked),
            "top_k_residual_peers": top_peers,
        })

    transitions: list[dict[str, Any]] = []
    for i in range(len(snapshots) - 1):
        prev_snap = snapshots[i]
        next_snap = snapshots[i + 1]
        prev_map = peer_maps[i]
        next_map = peer_maps[i + 1]
        prev_top = top_k_lists[i]
        next_top = top_k_lists[i + 1]

        # 1. Top-K Anchor Spearman: rank correlation of cutoff_i's top-K peers between i and i+1
        common_top = [pid for pid in prev_top if pid in next_map]
        top_k_spearman = spearman_rank_corr(
            [prev_map[pid] for pid in common_top],
            [next_map[pid] for pid in common_top],
            min_len=3,
        )

        # 2. Union Top-K Spearman: rank correlation over S_i U S_{i+1}
        union_ids = sorted((set(prev_top) | set(next_top)) & set(prev_map.keys()) & set(next_map.keys()))
        union_top_k_spearman = spearman_rank_corr(
            [prev_map[pid] for pid in union_ids],
            [next_map[pid] for pid in union_ids],
            min_len=3,
        )

        # 3. Full-Universe Peer Residual Spearman: all common valid peers
        common_all = sorted(set(prev_map.keys()) & set(next_map.keys()))
        full_peer_spearman = spearman_rank_corr(
            [prev_map[pid] for pid in common_all],
            [next_map[pid] for pid in common_all],
            min_len=3,
        )

        # 4. Top-K set overlap / Jaccard & residual-correlation persistence
        set_prev = set(prev_top)
        set_next = set(next_top)
        overlap_ids = sorted(set_prev & set_next)
        union_set = set_prev | set_next
        jaccard = round(len(overlap_ids) / len(union_set), 6) if union_set else 0.0
        overlap_ratio = round(len(overlap_ids) / float(top_k), 6)

        in_win_mean = (
            round(float(np.mean([prev_map[pid] for pid in common_top])), 6) if common_top else None
        )
        next_win_mean = (
            round(float(np.mean([next_map[pid] for pid in common_top])), 6) if common_top else None
        )
        corr_retention = (
            round(next_win_mean / in_win_mean, 6)
            if (in_win_mean is not None and next_win_mean is not None and abs(in_win_mean) > 1e-9)
            else None
        )

        transitions.append({
            "from_cutoff": prev_snap["cutoff_date"],
            "to_cutoff": next_snap["cutoff_date"],
            "n_common_top_k": len(common_top),
            "n_common_all_peers": len(common_all),
            "top_k_spearman": top_k_spearman,
            "union_top_k_spearman": union_top_k_spearman,
            "full_peer_spearman": full_peer_spearman,
            "top_k_overlap_count": len(overlap_ids),
            "top_k_overlap_ids": overlap_ids,
            "top_k_overlap_ratio": overlap_ratio,
            "top_k_jaccard": jaccard,
            "top_k_in_window_mean_corr": in_win_mean,
            "top_k_next_window_mean_corr": next_win_mean,
            "top_k_corr_retention": corr_retention,
        })

    target_meta = metadata.get(target_id, {"stock_id": target_id, "stock_name": target_id, "industry_category": "unknown"})
    persistent_peers = [
        {
            "peer_id": pid,
            "peer_name": metadata.get(pid, {}).get("stock_name", pid),
            "appearances": int(cnt),
            "appearance_rate": round(cnt / float(len(snapshots)), 4),
        }
        for pid, cnt in sorted(peer_appearances.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return {
        "schema_version": "mp-gated-stock-stability-target-v1",
        "target_id": target_id,
        "target_name": target_meta.get("stock_name", target_id),
        "industry_category": target_meta.get("industry_category", "unknown"),
        "thematic_group": target_meta.get("thematic_group", "其他"),
        "proxy_id": proxy_id,
        "window": window,
        "top_k": top_k,
        "n_cutoffs": len(snapshots),
        "cutoffs": [s["cutoff_date"] for s in snapshots],
        "window_overlap_verified": True,
        "target_excluded_verified": True,
        "proxy_excluded_verified": True,
        "snapshots": snapshots,
        "transitions": transitions,
        "persistent_top_k_peers": persistent_peers,
        "summary": {
            "top_k_spearman": _safe_summary([t["top_k_spearman"] for t in transitions]),
            "union_top_k_spearman": _safe_summary([t["union_top_k_spearman"] for t in transitions]),
            "full_peer_spearman": _safe_summary([t["full_peer_spearman"] for t in transitions]),
            "top_k_jaccard": _safe_summary([t["top_k_jaccard"] for t in transitions]),
            "top_k_overlap_ratio": _safe_summary([t["top_k_overlap_ratio"] for t in transitions]),
            "top_k_in_window_mean_corr": _safe_summary([t["top_k_in_window_mean_corr"] for t in transitions]),
            "top_k_next_window_mean_corr": _safe_summary([t["top_k_next_window_mean_corr"] for t in transitions]),
        },
        "disclosure": {
            "gnn_trained": False,
            "dqn_retrained": False,
            "ri_001": "OPEN",
            "ri_002": "OPEN",
        },
    }


def evaluate_target_stability(
    bars_by_id: dict[str, pd.DataFrame],
    metadata: dict[str, dict[str, Any]],
    target_id: str,
    cutoffs: list[str] | None = None,
    proxy_id: str = MARKET_PROXY,
    window: int = 60,
    top_k: int = 5,
    min_cutoffs: int = 4,
) -> dict[str, Any]:
    """Evaluate PIT rolling rank-stability of top-K residual peers for a single target stock."""
    if target_id == proxy_id:
        raise ValueError(f"target_id must not equal proxy_id '{proxy_id}'")
    if top_k < 3:
        raise ValueError(f"top_k must be >= 3 for Spearman rank-stability, got {top_k}")
    if target_id not in bars_by_id:
        raise KeyError(f"target_id '{target_id}' not in bars_by_id")

    chosen_cutoffs = (
        list(cutoffs)
        if cutoffs is not None
        else select_non_overlapping_cutoffs(
            bars_by_id, proxy_id=proxy_id, window=window, min_cutoffs=min_cutoffs
        )
    )
    bounds = _validate_non_overlapping_cutoffs(
        bars_by_id, chosen_cutoffs, window=window, min_cutoffs=min_cutoffs
    )
    states = [
        _compute_pit_residual_cutoff_state(bars_by_id, b["cutoff_date"], proxy_id=proxy_id, window=window)
        for b in bounds
    ]
    return _evaluate_target_from_states(
        states=states,
        bounds=bounds,
        metadata=metadata,
        target_id=target_id,
        proxy_id=proxy_id,
        window=window,
        top_k=top_k,
    )


def evaluate_universe_stability(
    bars_by_id: dict[str, pd.DataFrame],
    metadata: dict[str, dict[str, Any]],
    targets: list[str] | None = None,
    cutoffs: list[str] | None = None,
    proxy_id: str = MARKET_PROXY,
    window: int = 60,
    top_k: int = 5,
    min_cutoffs: int = 4,
) -> dict[str, Any]:
    """Evaluate PIT rolling rank-stability across the full universe (excluding `proxy_id`)."""
    if top_k < 3:
        raise ValueError(f"top_k must be >= 3 for Spearman rank-stability, got {top_k}")

    chosen_cutoffs = (
        list(cutoffs)
        if cutoffs is not None
        else select_non_overlapping_cutoffs(
            bars_by_id, proxy_id=proxy_id, window=window, min_cutoffs=min_cutoffs
        )
    )
    bounds = _validate_non_overlapping_cutoffs(
        bars_by_id, chosen_cutoffs, window=window, min_cutoffs=min_cutoffs
    )

    if targets is None:
        target_ids = sorted([sid for sid in bars_by_id.keys() if sid != proxy_id])
    else:
        target_ids = [sid for sid in dict.fromkeys(targets) if sid != proxy_id]
    if not target_ids:
        raise ValueError("No valid target stocks available after excluding proxy_id")

    # Precompute strictly PIT residual vectors once per cutoff (shared across targets, zero look-ahead)
    states = [
        _compute_pit_residual_cutoff_state(bars_by_id, b["cutoff_date"], proxy_id=proxy_id, window=window)
        for b in bounds
    ]

    per_target: dict[str, dict[str, Any]] = {}
    all_top_k_spearman: list[float | None] = []
    all_union_spearman: list[float | None] = []
    all_full_spearman: list[float | None] = []
    all_jaccard: list[float | None] = []
    all_overlap: list[float | None] = []
    all_in_corr: list[float | None] = []
    all_next_corr: list[float | None] = []

    by_theme: dict[str, list[dict[str, Any]]] = {}
    for tid in target_ids:
        res = _evaluate_target_from_states(
            states=states,
            bounds=bounds,
            metadata=metadata,
            target_id=tid,
            proxy_id=proxy_id,
            window=window,
            top_k=top_k,
        )
        per_target[tid] = res
        by_theme.setdefault(res["thematic_group"], []).append(res)
        for tr in res["transitions"]:
            all_top_k_spearman.append(tr["top_k_spearman"])
            all_union_spearman.append(tr["union_top_k_spearman"])
            all_full_spearman.append(tr["full_peer_spearman"])
            all_jaccard.append(tr["top_k_jaccard"])
            all_overlap.append(tr["top_k_overlap_ratio"])
            all_in_corr.append(tr["top_k_in_window_mean_corr"])
            all_next_corr.append(tr["top_k_next_window_mean_corr"])

    thematic_summary: dict[str, dict[str, Any]] = {}
    for theme, items in sorted(by_theme.items()):
        t_trs = [tr for item in items for tr in item["transitions"]]
        thematic_summary[theme] = {
            "n_targets": len(items),
            "top_k_spearman_mean": _safe_summary([tr["top_k_spearman"] for tr in t_trs])["mean"],
            "full_peer_spearman_mean": _safe_summary([tr["full_peer_spearman"] for tr in t_trs])["mean"],
            "top_k_jaccard_mean": _safe_summary([tr["top_k_jaccard"] for tr in t_trs])["mean"],
            "top_k_in_window_mean_corr": _safe_summary([tr["top_k_in_window_mean_corr"] for tr in t_trs])["mean"],
            "top_k_next_window_mean_corr": _safe_summary([tr["top_k_next_window_mean_corr"] for tr in t_trs])["mean"],
        }

    target_leaderboard = [
        {
            "target_id": tid,
            "target_name": res["target_name"],
            "thematic_group": res["thematic_group"],
            "mean_top_k_spearman": res["summary"]["top_k_spearman"]["mean"],
            "mean_full_peer_spearman": res["summary"]["full_peer_spearman"]["mean"],
            "mean_top_k_jaccard": res["summary"]["top_k_jaccard"]["mean"],
            "mean_top_k_overlap_ratio": res["summary"]["top_k_overlap_ratio"]["mean"],
            "mean_in_window_corr": res["summary"]["top_k_in_window_mean_corr"]["mean"],
            "mean_next_window_corr": res["summary"]["top_k_next_window_mean_corr"]["mean"],
        }
        for tid, res in per_target.items()
    ]
    target_leaderboard.sort(
        key=lambda r: (
            r["mean_full_peer_spearman"] if r["mean_full_peer_spearman"] is not None else -9.0,
            r["target_id"],
        ),
        reverse=True,
    )

    return {
        "schema_version": "mp-gated-stock-stability-universe-v1",
        "proxy_id": proxy_id,
        "window": window,
        "top_k": top_k,
        "n_targets": len(target_ids),
        "n_cutoffs": len(chosen_cutoffs),
        "n_transitions_per_target": len(chosen_cutoffs) - 1,
        "cutoff_windows": bounds,
        "window_overlap_verified": True,
        "target_excluded_verified": True,
        "proxy_excluded_verified": True,
        "universe_summary": {
            "top_k_spearman": _safe_summary(all_top_k_spearman),
            "union_top_k_spearman": _safe_summary(all_union_spearman),
            "full_peer_spearman": _safe_summary(all_full_spearman),
            "top_k_jaccard": _safe_summary(all_jaccard),
            "top_k_overlap_ratio": _safe_summary(all_overlap),
            "top_k_in_window_mean_corr": _safe_summary(all_in_corr),
            "top_k_next_window_mean_corr": _safe_summary(all_next_corr),
        },
        "thematic_summary": thematic_summary,
        "target_leaderboard": target_leaderboard,
        "per_target": per_target,
        "disclosure": {
            "market_proxy_note": "0050 ETF used as market-return proxy (not total-return TAIEX).",
            "gnn_trained": False,
            "dqn_retrained": False,
            "ri_001": "OPEN",
            "ri_002": "OPEN",
        },
    }


def write_stability_markdown(report: dict[str, Any], out_md: Path) -> Path:
    """Write a concise Traditional Chinese Markdown report for universe stability evaluation."""
    us = report["universe_summary"]
    lines = [
        "# MP-Gated Stock Phase 2｜PIT 滾動殘差相關穩定性與多截點評估報告",
        "",
        f"- **樣本池標的數**：`{report['n_targets']}` 檔（嚴格排除標的自身與市場代理 `{report['proxy_id']}`）",
        f"- **滾動視窗與 Top-K**：`window={report['window']}d`、`top_k={report['top_k']}`",
        f"- **非重疊 PIT 截點數**：`{report['n_cutoffs']}` 個（`window_overlap_verified={report['window_overlap_verified']}`）",
        f"- **研究邊界**：`gnn_trained={report['disclosure']['gnn_trained']}`、`dqn_retrained={report['disclosure']['dqn_retrained']}`、`RI-001={report['disclosure']['ri_001']}`、`RI-002={report['disclosure']['ri_002']}`",
        "",
        "## 1. 非重疊 PIT 截點區間",
        "",
        "| Cutoff | Window Start | Window End | Sessions |",
        "|---|---|---|---:|",
    ]
    for b in report["cutoff_windows"]:
        lines.append(
            f"| {b['cutoff_date']} | {b['window_start_date']} | {b['window_end_date']} | {b['window_sessions']} |"
        )
    lines.extend([
        "",
        "## 2. 全樣本池相鄰截點穩定性摘要",
        "",
        "| 指標 | 樣本數 | Mean | Median | Min | Max | Std |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for key, label in (
        ("top_k_spearman", "Top-5 Anchor Spearman"),
        ("union_top_k_spearman", "Union Top-5 Spearman"),
        ("full_peer_spearman", "Full-Peer Residual Spearman"),
        ("top_k_jaccard", "Top-5 Jaccard"),
        ("top_k_overlap_ratio", "Top-5 Overlap Ratio"),
        ("top_k_in_window_mean_corr", "Top-5 In-Window Mean Residual Corr"),
        ("top_k_next_window_mean_corr", "Top-5 Next-Window Mean Residual Corr"),
    ):
        s = us[key]
        def _fmt(v: Any) -> str:
            return f"{v:+.4f}" if isinstance(v, (int, float)) else "N/A"
        lines.append(
            f"| {label} | {s['count']} | {_fmt(s['mean'])} | {_fmt(s['median'])} | "
            f"{_fmt(s['min'])} | {_fmt(s['max'])} | {_fmt(s['std'])} |"
        )
    lines.extend([
        "",
        "## 3. 主題族群分層摘要",
        "",
        "| 主題族群 | 標的數 | Top-5 Spearman Mean | Full-Peer Spearman Mean | Top-5 Jaccard Mean | In-Window Corr | Next-Window Corr |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for theme, row in report["thematic_summary"].items():
        def _f(v: Any) -> str:
            return f"{v:+.4f}" if isinstance(v, (int, float)) else "N/A"
        lines.append(
            f"| {theme} | {row['n_targets']} | {_f(row['top_k_spearman_mean'])} | "
            f"{_f(row['full_peer_spearman_mean'])} | {_f(row['top_k_jaccard_mean'])} | "
            f"{_f(row['top_k_in_window_mean_corr'])} | {_f(row['top_k_next_window_mean_corr'])} |"
        )
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_md


def run_snapshot_evaluation(
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    window: int = 60,
    top_k: int = 5,
    min_cutoffs: int = 4,
    proxy_id: str = MARKET_PROXY,
    targets: list[str] | None = None,
    verify_hashes: bool = True,
    out_json: Path | None = None,
    out_md: Path | None = None,
) -> dict[str, Any]:
    """Load cached PIT snapshot, verify SHA-256 hashes, and run multi-cutoff stability eval."""
    bars_by_id, metadata, manifest = load_snapshot(Path(snapshot_dir), verify_hashes=verify_hashes)
    report = evaluate_universe_stability(
        bars_by_id=bars_by_id,
        metadata=metadata,
        targets=targets,
        proxy_id=proxy_id,
        window=window,
        top_k=top_k,
        min_cutoffs=min_cutoffs,
    )
    report["snapshot_manifest"] = {
        "snapshot_created_at": manifest.get("snapshot_created_at"),
        "start_date": manifest.get("start_date"),
        "end_date": manifest.get("end_date"),
        "fetched_count": manifest.get("fetched_count"),
        "metadata_sha256": manifest.get("metadata_sha256"),
    }
    if out_json is not None:
        out_json = Path(out_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report["out_json_sha256"] = sha256_file(out_json)
    if out_md is not None:
        write_stability_markdown(report, Path(out_md))
        report["out_md_sha256"] = sha256_file(Path(out_md))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MP-Gated Stock PIT Rolling Correlation Stability Evaluator")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--window", type=int, default=60)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--min-cutoffs", type=int, default=4)
    parser.add_argument("--proxy-id", type=str, default=MARKET_PROXY)
    parser.add_argument("--out-json", type=Path, default=None)
    parser.add_argument("--out-md", type=Path, default=None)
    args = parser.parse_args(argv)

    report = run_snapshot_evaluation(
        snapshot_dir=args.snapshot_dir,
        window=args.window,
        top_k=args.top_k,
        min_cutoffs=args.min_cutoffs,
        proxy_id=args.proxy_id,
        out_json=args.out_json,
        out_md=args.out_md,
    )
    summary_payload = {
        "schema_version": report["schema_version"],
        "n_targets": report["n_targets"],
        "n_cutoffs": report["n_cutoffs"],
        "window": report["window"],
        "top_k": report["top_k"],
        "cutoff_windows": [
            f"{b['cutoff_date']} ({b['window_start_date']}..{b['window_end_date']}, n={b['window_sessions']})"
            for b in report["cutoff_windows"]
        ],
        "universe_summary": {
            k: {"n": v["count"], "mean": v["mean"], "median": v["median"], "std": v["std"]}
            for k, v in report["universe_summary"].items()
        },
        "thematic_summary": report["thematic_summary"],
        "disclosure": report["disclosure"],
    }
    print(json.dumps(summary_payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
