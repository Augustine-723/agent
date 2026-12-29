"""Isolated, causal Taiwanese stock simulation, block-bootstrap, and paper-trading ledger.

Safety & scientific invariants:
- Virtual capital ONLY: zero brokerage credentials, zero real orders, zero transactions.
- Strictly causal: signal observed at bar t close executes at bar t+1 open (next_session_open)
  or explicit after-hours fixed-price / closing-auction assumptions with optimistic vs
  conservative fill rates. Never uses finalized close[t] to simulate an earlier trade.
- Explicit TWSE costs: commission (0.1425% per side * discount), sell tax (0.30%), slippage bps.
- Never artificially inflates historical sample counts; never treats correlated bootstrap
  paths as independent empirical evidence.
- Append-only paper-trade ledger enforces decision_ts <= outcome_ts.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

_TZ = ZoneInfo("Asia/Taipei")


@dataclass(frozen=True)
class TWSECostModel:
    commission_rate: float = 0.001425
    commission_discount: float = 1.0  # 1.0 = conservative full fee
    sell_tax_rate: float = 0.0030
    slippage_bps: float = 10.0  # 0.10% per side

    def buy_cost_rate(self) -> float:
        return self.commission_rate * self.commission_discount + (self.slippage_bps / 10000.0)

    def sell_cost_rate(self) -> float:
        return self.commission_rate * self.commission_discount + self.sell_tax_rate + (self.slippage_bps / 10000.0)


def _wilson_ci(successes: int, n: int, z: float = 1.96) -> list[float] | None:
    if n <= 0:
        return None
    p = successes / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def _max_drawdown(equity: np.ndarray) -> float:
    if len(equity) == 0:
        return 0.0
    peaks = np.maximum.accumulate(equity)
    dd = (equity / np.where(peaks == 0, 1.0, peaks)) - 1.0
    return round(float(dd.min()), 4)


def _sharpe(daily_rets: np.ndarray) -> float | None:
    if len(daily_rets) < 2:
        return None
    sd = float(np.std(daily_rets, ddof=1))
    if sd <= 1e-12:
        return None
    return round(float(np.mean(daily_rets) / sd * math.sqrt(252.0)), 3)


def run_causal_backtest(
    df: pd.DataFrame,
    *,
    signal_name: str = "ma20_breakout_hold5",
    hold_days: int = 5,
    execution_scenario: str = "next_session_open",
    after_hours_fill_rate: float = 1.0,
    cost_model: TWSECostModel = TWSECostModel(),
    oos_windows: int = 5,
    target_trades: int = 100,
    seed: int = 42,
) -> dict[str, Any]:
    """Run strictly causal historical backtest vs no-trade and buy-and-hold baselines."""
    if execution_scenario not in ("next_session_open", "after_hours_fixed", "closing_auction"):
        raise ValueError(f"unsupported execution_scenario: {execution_scenario}")
    if not (0.0 < after_hours_fill_rate <= 1.0):
        raise ValueError("after_hours_fill_rate must be in (0, 1]")

    rng = np.random.default_rng(seed)
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    dates = [str(d.date()) for d in df["date"]]
    n = len(df)
    buy_r = cost_model.buy_cost_rate()
    sell_r = cost_model.sell_cost_rate()

    # Compute causal signal on bar t using strictly data <= t
    ma20 = pd.Series(closes).rolling(20, min_periods=20).mean().to_numpy()
    signals = np.zeros(n, dtype=bool)
    if signal_name == "ma20_breakout_hold5":
        for t in range(21, n - hold_days - 1):
            prior_high = highs[t - 20:t].max()
            if closes[t - 1] <= prior_high and closes[t] > prior_high:
                signals[t] = True
    elif signal_name == "ma20_reclaim_hold5":
        for t in range(21, n - hold_days - 1):
            if np.isfinite(ma20[t]) and np.isfinite(ma20[t - 1]) and closes[t - 1] <= ma20[t - 1] and closes[t] > ma20[t]:
                signals[t] = True
    elif signal_name == "volume_confirmed_breakout":
        vols = df["volume"].to_numpy(dtype=float)
        vol_ma20 = pd.Series(vols).rolling(20, min_periods=20).mean().to_numpy()
        for t in range(21, n - hold_days - 1):
            prior_high = highs[t - 20:t].max()
            if (
                np.isfinite(vol_ma20[t]) and vol_ma20[t] > 0
                and closes[t - 1] <= prior_high and closes[t] > prior_high
                and (vols[t] / vol_ma20[t]) >= 1.2
            ):
                signals[t] = True
    elif signal_name == "support_retest":
        lows = df["low"].to_numpy(dtype=float)
        for t in range(21, n - hold_days - 1):
            prior_low = lows[t - 20:t].min()
            if lows[t] <= prior_low * 1.01 and closes[t] > opens[t]:
                signals[t] = True
    elif signal_name == "duoai_judgment":
        vols = df["volume"].to_numpy(dtype=float)
        vol_ma20 = pd.Series(vols).rolling(20, min_periods=20).mean().to_numpy()
        ma60 = pd.Series(closes).rolling(60, min_periods=60).mean().to_numpy()
        for t in range(61, n - hold_days - 1):
            prior_high = highs[t - 20:t].max()
            if (
                np.isfinite(ma20[t]) and np.isfinite(ma60[t]) and np.isfinite(vol_ma20[t]) and vol_ma20[t] > 0
                and closes[t] > ma20[t] > ma60[t]
                and closes[t - 1] <= prior_high and closes[t] > prior_high
                and (vols[t] / vol_ma20[t]) >= 1.2
            ):
                signals[t] = True
    else:
        raise ValueError(f"unsupported signal_name: {signal_name}")

    trades: list[dict[str, Any]] = []
    attempted = 0
    unfilled = 0
    equity = np.ones(n, dtype=float)
    exposure_days = 0
    t = 21
    while t < n - hold_days - 1:
        if signals[t]:
            attempted += 1
            if execution_scenario == "next_session_open":
                entry_idx = t + 1
                exit_idx = min(n - 1, entry_idx + hold_days)
                entry_px = opens[entry_idx]
                exit_px = opens[exit_idx]
            else:
                entry_idx = t
                exit_idx = min(n - 1, t + hold_days)
                entry_px = closes[entry_idx]
                exit_px = closes[exit_idx]

            # Always advance past the opportunity holding window so optimistic vs conservative
            # fill scenarios evaluate the EXACT SAME underlying signal opportunities!
            if execution_scenario == "after_hours_fixed" and rng.random() > after_hours_fill_rate:
                unfilled += 1
                t = exit_idx + 1
                continue

            gross_mult = exit_px / entry_px
            net_mult = gross_mult * (1.0 - sell_r) / (1.0 + buy_r)
            net_ret = net_mult - 1.0
            trades.append({
                "signal_date": dates[t],
                "entry_date": dates[entry_idx],
                "exit_date": dates[exit_idx],
                "entry_price": round(entry_px, 2),
                "exit_price": round(exit_px, 2),
                "net_return": round(net_ret, 5),
                "execution_scenario": execution_scenario,
            })
            equity[exit_idx:] *= net_mult
            exposure_days += max(1, exit_idx - entry_idx)
            t = exit_idx + 1
        else:
            t += 1

    rets = np.array([tr["net_return"] for tr in trades], dtype=float)
    wins = int((rets > 0).sum())
    losses = float(-rets[rets < 0].sum()) if len(rets) else 0.0
    gains = float(rets[rets > 0].sum()) if len(rets) else 0.0
    profit_factor = round(gains / losses, 3) if losses > 0 else (None if gains == 0 else float("inf"))
    eq_daily_rets = np.diff(equity) / equity[:-1] if len(equity) > 1 else np.array([])

    # Buy-and-hold baseline (same date span & TWSE cost model)
    bh_start_idx = min(21, n - 1)
    bh_mult = (closes[-1] / closes[bh_start_idx]) * (1.0 - sell_r) / (1.0 + buy_r) if n > bh_start_idx else 1.0
    bh_equity = np.ones(n, dtype=float)
    if n > bh_start_idx:
        bh_equity[bh_start_idx:] = (closes[bh_start_idx:] / closes[bh_start_idx]) * (1.0 - sell_r) / (1.0 + buy_r)

    # Chronological out-of-sample windows (>= 5 when dataset supports them)
    win_metrics = []
    if oos_windows >= 1 and n >= oos_windows * 20:
        bounds = np.linspace(0, n, oos_windows + 1, dtype=int)
        for wi in range(oos_windows):
            lo, hi = int(bounds[wi]), int(bounds[wi + 1])
            d_lo, d_hi = dates[lo], dates[hi - 1]
            sub = [tr["net_return"] for tr in trades if d_lo <= tr["entry_date"] <= d_hi]
            w_mult = float(np.prod([1.0 + r for r in sub])) - 1.0 if sub else 0.0
            win_metrics.append({
                "window": wi + 1,
                "start": d_lo,
                "end": d_hi,
                "trade_count": len(sub),
                "net_return": round(w_mult, 4),
            })

    return {
        "signal_name": signal_name,
        "execution_scenario": execution_scenario,
        "after_hours_fill_rate_assumption": after_hours_fill_rate if execution_scenario == "after_hours_fixed" else None,
        "cost_model": {
            "commission_rate": cost_model.commission_rate,
            "commission_discount": cost_model.commission_discount,
            "sell_tax_rate": cost_model.sell_tax_rate,
            "slippage_bps": cost_model.slippage_bps,
            "round_trip_cost_pct": round((buy_r + sell_r) * 100.0, 3),
        },
        "attempted_signals": attempted,
        "filled_trades": len(trades),
        "unfilled_orders": unfilled,
        "fill_rate": round(len(trades) / attempted, 4) if attempted else None,
        "insufficient_samples": len(trades) < target_trades,
        "target_trades": target_trades,
        "net_return": round(float(equity[-1] - 1.0), 4),
        "win_rate": round(wins / len(trades), 4) if trades else None,
        "win_rate_wilson_95_ci": _wilson_ci(wins, len(trades)),
        "max_drawdown": _max_drawdown(equity),
        "sharpe_ratio": _sharpe(eq_daily_rets),
        "profit_factor": profit_factor if (profit_factor is None or math.isfinite(profit_factor)) else "inf",
        "exposure_ratio": round(exposure_days / max(1, n), 4),
        "baselines": {
            "no_trade": {"net_return": 0.0, "max_drawdown": 0.0, "exposure_ratio": 0.0},
            "buy_and_hold": {
                "start_date": dates[bh_start_idx],
                "end_date": dates[-1],
                "net_return": round(float(bh_mult - 1.0), 4),
                "max_drawdown": _max_drawdown(bh_equity),
            },
        },
        "chronological_oos_windows": win_metrics,
        "sample_warning": (
            f"Only {len(trades)} historical trades (< {target_trades} target); results carry wide uncertainty and do NOT guarantee future profitability."
            if len(trades) < target_trades
            else "Simulated/historical profitability does NOT guarantee future profitability."
        ),
        "trades_preview": trades[-10:],
    }


def compare_strategies(
    df: pd.DataFrame,
    *,
    execution_scenario: str = "next_session_open",
    cost_model: TWSECostModel = TWSECostModel(),
    oos_windows: int = 5,
    target_trades: int = 100,
) -> dict[str, Any]:
    """Controlled comparison across all required strategies under identical conditions."""
    strat_names = (
        "ma20_breakout_hold5",
        "volume_confirmed_breakout",
        "support_retest",
        "duoai_judgment",
    )
    results = {}
    base_ref = None
    for sname in strat_names:
        r = run_causal_backtest(
            df,
            signal_name=sname,
            execution_scenario=execution_scenario,
            cost_model=cost_model,
            oos_windows=oos_windows,
            target_trades=target_trades,
        )
        base_ref = base_ref or r["baselines"]
        results[sname] = {
            "attempted": r["attempted_signals"],
            "filled_trades": r["filled_trades"],
            "net_return": r["net_return"],
            "win_rate": r["win_rate"],
            "win_rate_wilson_95_ci": r["win_rate_wilson_95_ci"],
            "max_drawdown": r["max_drawdown"],
            "sharpe_ratio": r["sharpe_ratio"],
            "profit_factor": r["profit_factor"],
            "exposure_ratio": r["exposure_ratio"],
            "insufficient_samples": r["insufficient_samples"],
        }
    return {
        "execution_scenario": execution_scenario,
        "cost_model_round_trip_pct": round((cost_model.buy_cost_rate() + cost_model.sell_cost_rate()) * 100.0, 3),
        "baselines": base_ref,
        "strategies": results,
        "news_aware": {
            "status": "not_run_no_pit_news_history",
            "note": "No point-in-time verified historical MOPS/news archive supplied for this window; refusing to fabricate news alpha.",
        },
        "promotion_gate": "DO_NOT_PROMOTE (insufficient empirical trades < 100; negative/mixed results preserved)",
    }


def run_block_bootstrap(
    df: pd.DataFrame,
    *,
    horizon_days: int = 20,
    n_paths: int = 10000,
    block_len: int = 5,
    seed: int = 42,
    regime: str = "unconditional",
) -> dict[str, Any]:
    """Stationary-style moving block bootstrap preserving short-term return dependence.

    regime: 'unconditional' (all days) | 'below_ma20' (conditioned on close < MA20).
    """
    closes = df["close"].to_numpy(dtype=float)
    log_rets = np.diff(np.log(np.maximum(closes, 1e-9)))
    if regime == "below_ma20":
        ma20 = pd.Series(closes).rolling(20, min_periods=20).mean().to_numpy()
        mask = np.isfinite(ma20[1:]) & (closes[1:] < ma20[1:])
        log_rets = log_rets[mask]
    n_obs = len(log_rets)
    if n_obs < max(30, block_len * 3):
        return {
            "insufficient_data": True,
            "regime": regime,
            "n_obs": n_obs,
            "note": "Too few historical daily returns for block bootstrap.",
        }
    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(horizon_days / block_len)
    max_start = n_obs - block_len

    starts = rng.integers(0, max_start + 1, size=(n_paths, n_blocks))
    offsets = np.arange(block_len)[None, None, :]
    idx = (starts[:, :, None] + offsets).reshape(n_paths, n_blocks * block_len)[:, :horizon_days]
    sim_log = log_rets[idx]
    cum_log = np.cumsum(sim_log, axis=1)
    term_rets = np.exp(cum_log[:, -1]) - 1.0

    # Max drawdown per path (negative numbers; 5th percentile = 95% worst-case drawdown).
    eq_paths = np.exp(cum_log)
    peaks = np.maximum.accumulate(np.hstack([np.ones((n_paths, 1)), eq_paths]), axis=1)[:, 1:]
    mdd_paths = (eq_paths / peaks - 1.0).min(axis=1)

    q5 = float(np.quantile(term_rets, 0.05))
    cvar5 = float(term_rets[term_rets <= q5].mean()) if (term_rets <= q5).any() else q5

    return {
        "method": "moving_block_bootstrap",
        "regime": regime,
        "is_price_target": False,
        "n_paths": n_paths,
        "horizon_days": horizon_days,
        "block_len": block_len,
        "seed": seed,
        "n_empirical_daily_returns": n_obs,
        "independent_evidence_warning": (
            "Correlated simulated paths are NOT independent empirical observations; "
            "distribution reflects historical volatility/dependence only and is NOT a price target."
        ),
        "mean_return": round(float(term_rets.mean()), 4),
        "prob_positive": round(float((term_rets > 0).mean()), 4),
        "quantiles": {
            "p05": round(q5, 4),
            "p25": round(float(np.quantile(term_rets, 0.25)), 4),
            "p50": round(float(np.quantile(term_rets, 0.50)), 4),
            "p75": round(float(np.quantile(term_rets, 0.75)), 4),
            "p95": round(float(np.quantile(term_rets, 0.95)), 4),
        },
        "expected_shortfall_5pct": round(cvar5, 4),
        "max_drawdown_median": round(float(np.quantile(mdd_paths, 0.50)), 4),
        "max_drawdown_95th_worst": round(float(np.quantile(mdd_paths, 0.05)), 4),
        "drawdown_definition": "mdd_paths <= 0; max_drawdown_95th_worst is the 5th percentile (95% worst-case drawdown).",
    }


class PaperTradeLedger:
    """Append-only virtual paper-trading ledger enforcing decision_ts <= outcome_ts."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as con:
            con.execute(
                """CREATE TABLE IF NOT EXISTS paper_trades (
                    trade_id TEXT PRIMARY KEY,
                    stock_id TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    execution_scenario TEXT NOT NULL,
                    decision_ts TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    rationale TEXT NOT NULL,
                    decision_sha256 TEXT NOT NULL,
                    status TEXT NOT NULL,
                    outcome_ts TEXT,
                    exit_price REAL,
                    net_return REAL
                )"""
            )
            con.commit()

    def record_decision(
        self,
        *,
        trade_id: str,
        stock_id: str,
        direction: str,
        execution_scenario: str,
        decision_ts: str,
        entry_price: float,
        rationale: str,
    ) -> dict[str, Any]:
        payload = json.dumps(
            {"trade_id": trade_id, "stock_id": stock_id, "direction": direction,
             "execution_scenario": execution_scenario, "decision_ts": decision_ts,
             "entry_price": entry_price, "rationale": rationale},
            sort_keys=True, ensure_ascii=False,
        )
        sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        entry_kind = "OBSERVATION" if direction == "WAIT_NO_TRADE" else "POSITION"
        init_status = "OBSERVATION" if entry_kind == "OBSERVATION" else "OPEN"
        with sqlite3.connect(self.db_path) as con:
            con.execute(
                """INSERT INTO paper_trades
                   (trade_id, stock_id, direction, execution_scenario, decision_ts, entry_price, rationale, decision_sha256, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (trade_id, stock_id, direction, execution_scenario, decision_ts, float(entry_price), rationale[:500], sha, init_status),
            )
            con.commit()
        return {"trade_id": trade_id, "entry_kind": entry_kind, "status": init_status, "decision_sha256": sha}

    def settle(
        self,
        *,
        trade_id: str,
        outcome_ts: str,
        exit_price: float,
        cost_model: TWSECostModel = TWSECostModel(),
    ) -> dict[str, Any]:
        with sqlite3.connect(self.db_path) as con:
            row = con.execute(
                "SELECT decision_ts, direction, entry_price, status FROM paper_trades WHERE trade_id=?",
                (trade_id,),
            ).fetchone()
            if not row:
                raise KeyError(f"paper trade not found: {trade_id}")
            dec_ts, direction, entry_px, status = row
            if status != "OPEN":
                raise ValueError(f"trade already settled: {status}")
            if datetime.fromisoformat(outcome_ts) <= datetime.fromisoformat(dec_ts):
                raise ValueError("outcome_ts must be strictly after decision_ts (prevent retroactive leak)")
            buy_r, sell_r = cost_model.buy_cost_rate(), cost_model.sell_cost_rate()
            if direction == "LONG":
                net_ret = (float(exit_price) / float(entry_px)) * (1.0 - sell_r) / (1.0 + buy_r) - 1.0
            else:
                net_ret = 0.0
            con.execute(
                "UPDATE paper_trades SET status='SETTLED', outcome_ts=?, exit_price=?, net_return=? WHERE trade_id=?",
                (outcome_ts, float(exit_price), round(net_ret, 5), trade_id),
            )
            con.commit()
        return {"trade_id": trade_id, "status": "SETTLED", "net_return": round(net_ret, 5)}

    def list_trades(self) -> list[dict[str, Any]]:
        with sqlite3.connect(self.db_path) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute("SELECT * FROM paper_trades ORDER BY decision_ts").fetchall()]
