"""Portfolio-aware virtual holding evaluation and multi-stock comparison.

Safety invariants:
- Virtual holdings & isolated SQLite only: zero brokerage credentials or real orders.
- Explicitly distinguishes finite-horizon simulated actions (HOLD / PARTIAL_REDUCE /
  FULL_LIQUIDATE / ADD_EXPOSURE) from the existing binary-action DQN.
"""
from __future__ import annotations

from datetime import datetime
import math
from pathlib import Path
import sqlite3
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import financial_simulation as fs

_TZ = ZoneInfo("Asia/Taipei")


class HoldingsStore:
    """Isolated virtual holdings store (save / update / remove / list)."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as con:
            con.execute(
                """CREATE TABLE IF NOT EXISTS holdings (
                    stock_id TEXT PRIMARY KEY,
                    avg_cost REAL NOT NULL,
                    shares REAL NOT NULL,
                    cash_twd REAL NOT NULL,
                    risk_tolerance TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            con.commit()

    def save(self, stock_id: str, *, avg_cost: float, shares: float, cash_twd: float, risk_tolerance: str = "moderate") -> dict[str, Any]:
        if avg_cost <= 0 or shares < 0 or cash_twd < 0:
            raise ValueError("invalid holding values")
        if risk_tolerance not in ("conservative", "moderate", "aggressive"):
            raise ValueError("risk_tolerance must be conservative|moderate|aggressive")
        ts = datetime.now(_TZ).isoformat()
        with sqlite3.connect(self.db_path) as con:
            con.execute(
                """INSERT INTO holdings (stock_id, avg_cost, shares, cash_twd, risk_tolerance, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(stock_id) DO UPDATE SET
                     avg_cost=excluded.avg_cost,
                     shares=excluded.shares,
                     cash_twd=excluded.cash_twd,
                     risk_tolerance=excluded.risk_tolerance,
                     updated_at=excluded.updated_at""",
                (str(stock_id), float(avg_cost), float(shares), float(cash_twd), risk_tolerance, ts),
            )
            con.commit()
        return {"stock_id": str(stock_id), "avg_cost": float(avg_cost), "shares": float(shares),
                "cash_twd": float(cash_twd), "risk_tolerance": risk_tolerance, "updated_at": ts}

    def remove(self, stock_id: str) -> dict[str, Any]:
        with sqlite3.connect(self.db_path) as con:
            cur = con.execute("DELETE FROM holdings WHERE stock_id=?", (str(stock_id),))
            con.commit()
        return {"stock_id": str(stock_id), "removed": cur.rowcount > 0}

    def list_all(self) -> list[dict[str, Any]]:
        with sqlite3.connect(self.db_path) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute("SELECT * FROM holdings ORDER BY stock_id").fetchall()]


def evaluate_holding_actions(
    df: pd.DataFrame,
    *,
    avg_cost: float,
    shares: float,
    cash_twd: float,
    cost_model: fs.TWSECostModel = fs.TWSECostModel(),
    horizon_days: int = 20,
    n_paths: int = 10000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compare HOLD / PARTIAL_REDUCE_50PCT / FULL_LIQUIDATE / ADD_EXPOSURE_50PCT on paired bootstrap paths."""
    current_px = float(df["close"].iloc[-1])
    stock_val = shares * current_px
    total_nav = stock_val + cash_twd
    buy_r = cost_model.buy_cost_rate()
    sell_r = cost_model.sell_cost_rate()
    unrealized_pnl = (current_px - avg_cost) * shares
    unrealized_pct = (current_px / avg_cost - 1.0) if avg_cost > 0 else 0.0
    breakeven_px = avg_cost * (1.0 + buy_r) / max(1e-6, 1.0 - sell_r)

    closes = df["close"].to_numpy(dtype=float)
    log_rets = np.diff(np.log(np.maximum(closes, 1e-9)))
    rng = np.random.default_rng(seed)
    block_len = 5
    n_blocks = math.ceil(horizon_days / block_len)
    max_start = len(log_rets) - block_len
    if max_start < 1:
        return {"insufficient_data": True, "note": "Insufficient historical returns for holding simulation."}
    starts = rng.integers(0, max_start + 1, size=(n_paths, n_blocks))
    idx = (starts[:, :, None] + np.arange(block_len)[None, None, :]).reshape(n_paths, n_blocks * block_len)[:, :horizon_days]
    term_mult = np.exp(np.cumsum(log_rets[idx], axis=1)[:, -1])

    def _summarize(label: str, end_nav: np.ndarray, note: str = "") -> dict[str, Any]:
        rets = (end_nav / max(total_nav, 1e-9)) - 1.0
        q5 = float(np.quantile(rets, 0.05))
        cvar5 = float(rets[rets <= q5].mean()) if (rets <= q5).any() else q5
        return {
            "action": label,
            "mean_return": round(float(rets.mean()), 4),
            "median_return": round(float(np.median(rets)), 4),
            "p05_return": round(q5, 4),
            "p95_return": round(float(np.quantile(rets, 0.95)), 4),
            "cvar_5pct": round(cvar5, 4),
            "prob_positive_vs_now": round(float((rets > 0).mean()), 4),
            "note": note,
        }

    actions = [
        _summarize("HOLD", stock_val * term_mult + cash_twd),
        _summarize(
            "PARTIAL_REDUCE_50PCT",
            (stock_val * 0.5) * term_mult + cash_twd + (stock_val * 0.5) * (1.0 - sell_r),
            f"Deducts {sell_r*100:.3f}% sell cost on half position.",
        ),
        _summarize(
            "FULL_LIQUIDATE",
            np.full(n_paths, cash_twd + stock_val * (1.0 - sell_r)),
            f"Deducts {sell_r*100:.3f}% sell cost on full position; deterministic cash.",
        ),
    ]
    add_cost = stock_val * 0.5 * (1.0 + buy_r)
    if cash_twd >= add_cost and stock_val > 0:
        actions.append(_summarize(
            "ADD_EXPOSURE_50PCT",
            (stock_val * 1.5) * term_mult + (cash_twd - add_cost),
            f"Deducts {buy_r*100:.3f}% buy cost on added tranche.",
        ))
    else:
        actions.append({
            "action": "ADD_EXPOSURE_50PCT",
            "eligible": False,
            "note": "Insufficient cash (or zero existing shares) for 50% add-on.",
        })

    return {
        "current_close": current_px,
        "avg_cost": avg_cost,
        "shares": shares,
        "cash_twd": cash_twd,
        "total_nav_twd": round(total_nav, 2),
        "position_weight": round(stock_val / max(total_nav, 1e-9), 4),
        "unrealized_pnl_twd": round(unrealized_pnl, 2),
        "unrealized_pct": round(unrealized_pct, 4),
        "estimated_breakeven_price": round(breakeven_px, 2),
        "cost_model_round_trip_pct": round((buy_r + sell_r) * 100.0, 3),
        "horizon_days": horizon_days,
        "n_paths": n_paths,
        "dqn_binary_action_scope": (
            "HOLD / PARTIAL_REDUCE_50PCT / FULL_LIQUIDATE / ADD_EXPOSURE_50PCT are "
            "finite-horizon block-bootstrap simulations, NOT outputs of the binary-action DQN."
        ),
        "actions": actions,
    }


def summarize_security_metrics(
    df: pd.DataFrame,
    security_info: dict[str, Any],
    *,
    cost_model: fs.TWSECostModel,
    horizon_days: int = 20,
    seed: int = 42,
) -> dict[str, Any]:
    """Consistent per-security metrics for multi-stock comparison."""
    closes = df["close"].to_numpy(dtype=float)
    log_rets = np.diff(np.log(np.maximum(closes, 1e-9)))
    ann_vol = float(np.std(log_rets, ddof=1) * math.sqrt(252.0)) if len(log_rets) > 1 else None
    peaks = np.maximum.accumulate(closes)
    mdd = float((closes / np.where(peaks == 0, 1.0, peaks) - 1.0).min())
    total_ret = float(closes[-1] / closes[0] - 1.0) if len(closes) > 1 else 0.0
    boot = fs.run_block_bootstrap(df, horizon_days=horizon_days, n_paths=2000, block_len=5, seed=seed)
    return {
        "stock_id": security_info["stock_id"],
        "stock_name": security_info["stock_name"],
        "market": security_info["market"],
        "category": security_info["category"],
        "is_etf": bool(security_info.get("is_etf")),
        "history_rows": len(df),
        "latest_close": round(float(closes[-1]), 2),
        "round_trip_cost_pct": round((cost_model.buy_cost_rate() + cost_model.sell_cost_rate()) * 100.0, 3),
        "period_return": round(total_ret, 4),
        "annualized_vol": round(ann_vol, 4) if ann_vol is not None else None,
        "max_drawdown": round(mdd, 4),
        "bootstrap_20d_p50": boot.get("quantiles", {}).get("p50") if not boot.get("insufficient_data") else None,
        "bootstrap_20d_cvar5": boot.get("expected_shortfall_5pct") if not boot.get("insufficient_data") else None,
        "insufficient_data": bool(boot.get("insufficient_data", False)),
    }
