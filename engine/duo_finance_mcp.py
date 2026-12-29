"""Isolated, least-privilege stdio MCP server for DuoAI on-demand finance & paired Q simulation.

Reuses existing modules without duplication:
- financial_analysis.py (official TWSE/FinMind acquisition, indicators, CJK chart, teaching)
- financial_simulation.py (causal backtest, 7-strategy comparison, append-only PaperTradeLedger)
- stock_rl.on_demand_q (commit 9256fcb paired Monte Carlo Q(Cash)/Q(Long)/delta-Q evaluator)

Safety invariants:
- Virtual capital ONLY: zero brokerage credentials, zero real orders, zero background schedulers.
- Neural-network Dueling Double DQN Q-values are kept strictly separate from finite-horizon MC Q-values.
- All outputs (charts, paper-trade SQLite) stay inside the configured isolated finance_state dir.
"""
from __future__ import annotations

import argparse
from datetime import datetime, time as dt_time
import io
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from mcp.server.fastmcp import FastMCP

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

_STOCK_RL_ROOT = Path(os.environ.get("DUO_STOCK_RL_ROOT", "/home/augustine/openbot-sandbox/stock-rl-q"))
if _STOCK_RL_ROOT.is_dir() and str(_STOCK_RL_ROOT) not in sys.path:
    sys.path.insert(0, str(_STOCK_RL_ROOT))

import financial_analysis as fa  # noqa: E402
import financial_simulation as fs  # noqa: E402
import portfolio_eval as pe  # noqa: E402
import security_universe as su  # noqa: E402
from stock_rl import on_demand_q as odq  # noqa: E402

_TZ = ZoneInfo("Asia/Taipei")
_TRADING_CKPTS = Path(
    "/home/augustine/Desktop/News-Aware Attention-Based Deep Reinforcement Learning for Stock Trading/checkpoints"
)


def _df_to_ohlcv_csv_bytes(df, stock_id: str) -> bytes:
    buf = io.StringIO()
    buf.write("date,stock_id,open,close\n")
    for _, r in df.iterrows():
        d = r["date"].strftime("%Y-%m-%d")
        buf.write(f"{d},{stock_id},{float(r['open'])},{float(r['close'])}\n")
    return buf.getvalue().encode("utf-8")


def server(state_dir: str | Path) -> FastMCP:
    root = Path(state_dir).resolve()
    charts_dir = root / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    ledger = fs.PaperTradeLedger(root / "paper_trades.sqlite")
    holdings = pe.HoldingsStore(root / "holdings.sqlite")
    sec_master = su.SecurityMaster(root / "security_master_cache.json")

    mcp = FastMCP(
        "duo-finance",
        instructions=(
            "On-demand Taiwanese stock analysis, annotated CJK candlestick charts, "
            "paired finite-horizon Monte Carlo Q(Cash)/Q(Long) simulation (stock_rl 9256fcb), "
            "controlled strategy comparisons, and virtual-only append-only paper trading. "
            "No real orders, no brokerage credentials, no background scheduling."
        ),
    )

    @mcp.tool()
    def finance_analyze_stock(
        stock_id: str,
        project_id: str = "openbot-finance",
        hypothetical_close: float | None = None,
        include_disclosures: bool = False,
    ) -> dict:
        """Analyze a TWSE/OTC stock on demand with official data, indicators, CJK chart, and teaching notes."""
        tag = f"hyp_{int(hypothetical_close)}" if hypothetical_close is not None else "latest"
        chart_path = charts_dir / f"{stock_id}_{tag}.png"
        return fa.analyze_stock_on_demand(
            stock_id,
            project_id=project_id,
            hypothetical_close=hypothetical_close,
            include_disclosures=include_disclosures,
            chart_out_path=chart_path,
        )

    @mcp.tool()
    def finance_paired_q(
        stock_id: str,
        current_position: str = "Cash",
        execution: str = "next_session_open",
        horizon: int = 5,
        simulations: int = 10000,
        seed: int = 42,
    ) -> dict:
        """Evaluate paired finite-horizon Monte Carlo Q(Cash), Q(Long), and delta-Q via stock_rl.on_demand_q.

        Uses the latest completed regular trading bar (strictly NOT mixed with frozen DQN Q-values).
        """
        bundle = fa.fetch_stock_bundle(stock_id, days=420)
        raw_csv = _df_to_ohlcv_csv_bytes(bundle["df"], bundle["stock_id"])
        last_date = datetime.strptime(bundle["history_end"], "%Y-%m-%d").date()
        # Use finalized post-close timestamp of the actual latest completed bar (diagnostic historical mode).
        decision_dt = datetime.combine(last_date, dt_time(14, 0), tzinfo=_TZ)
        observed_dt = datetime.combine(last_date, dt_time(13, 45), tzinfo=_TZ)
        cfg = odq.QConfig(
            horizon=max(1, min(20, int(horizon))),
            draws=max(100, min(10000, int(simulations))),
            seed=int(seed),
        )
        q_res = odq.evaluate(
            raw_csv,
            stock_id=bundle["stock_id"],
            decision_at=decision_dt.isoformat(),
            observed_at=observed_dt.isoformat(),
            current_position=current_position,
            execution=execution,
            source="FinMind:TaiwanStockPrice",
            data_mode="historical_diagnostic",
            config=cfg,
        )
        return {
            "q_value_kind": "finite_horizon_paired_monte_carlo",
            "dqn_neural_q_included": False,
            "dqn_note": "Frozen 132-d multimodal Dueling Double DQN requires full 20:00 PIT feature pipeline and torch; kept strictly separate.",
            "stock_name": bundle["stock_name"],
            "latest_completed_bar": bundle["history_end"],
            "paired_q": q_res,
        }

    @mcp.tool()
    def finance_compare_strategies(
        stock_id: str,
        execution_scenario: str = "next_session_open",
    ) -> dict:
        """Compare no-trade, buy-and-hold, MA20 breakout, volume-confirmed breakout, support-retest, and duoai_judgment."""
        bundle = fa.fetch_stock_bundle(stock_id, days=400)
        return fs.compare_strategies(bundle["df"], execution_scenario=execution_scenario)

    @mcp.tool()
    def finance_paper_trade_record(
        trade_id: str,
        stock_id: str,
        direction: str,
        execution_scenario: str,
        decision_ts: str,
        entry_price: float,
        rationale: str,
    ) -> dict:
        """Record an immutable virtual paper-trade decision or WAIT_NO_TRADE observation."""
        return ledger.record_decision(
            trade_id=trade_id,
            stock_id=stock_id,
            direction=direction,
            execution_scenario=execution_scenario,
            decision_ts=decision_ts,
            entry_price=entry_price,
            rationale=rationale,
        )

    @mcp.tool()
    def finance_paper_trade_list() -> dict:
        """List all virtual paper-trade decisions and observations in the isolated ledger."""
        rows = ledger.list_trades()
        return {"count": len(rows), "trades": rows}

    @mcp.tool()
    def finance_dqn_status() -> dict:
        """Report honest compatibility audit of existing frozen Dueling Double DQN checkpoints."""
        groups = {}
        if _TRADING_CKPTS.is_dir():
            for d in sorted(_TRADING_CKPTS.iterdir()):
                if d.is_dir():
                    groups[d.name] = sorted(p.name for p in d.glob("*.pt"))
        try:
            import torch  # noqa: F401
            has_torch = True
        except Exception:
            has_torch = False
        return {
            "checkpoints_found": sum(len(v) for v in groups.values()),
            "groups": groups,
            "torch_available_in_finance_venv": has_torch,
            "inference_ready": False,
            "reason": (
                "Existing frozen Dueling Double DQN checkpoints require the original 132-d 60-day "
                "multimodal PIT feature schema (OHLCV + institutional flow + news embeddings) and "
                "frozen normalizer SHA at 20:00 cutoff; price-only vectors must NOT be fed into them."
            ),
            "retraining_performed": False,
        }

    @mcp.tool()
    def finance_resolve_security(query: str) -> dict:
        """Resolve any TWSE/TPEx stock or ETF by ticker, Chinese name, or English alias."""
        return sec_master.resolve(query)

    @mcp.tool()
    def finance_holding_save(stock_id: str, avg_cost: float, shares: float, cash_twd: float, risk_tolerance: str = "moderate") -> dict:
        """Save or update a virtual holding in the isolated private holdings store."""
        return holdings.save(stock_id, avg_cost=avg_cost, shares=shares, cash_twd=cash_twd, risk_tolerance=risk_tolerance)

    @mcp.tool()
    def finance_holding_remove(stock_id: str) -> dict:
        """Remove a virtual holding from the isolated private holdings store."""
        return holdings.remove(stock_id)

    @mcp.tool()
    def finance_holding_list() -> dict:
        """List all saved virtual holdings."""
        rows = holdings.list_all()
        return {"count": len(rows), "holdings": rows}

    @mcp.tool()
    def finance_evaluate_holding(stock_id: str, avg_cost: float, shares: float, cash_twd: float, horizon_days: int = 20) -> dict:
        """Evaluate HOLD / PARTIAL_REDUCE_50PCT / FULL_LIQUIDATE / ADD_EXPOSURE_50PCT using security-specific costs."""
        res = sec_master.resolve(stock_id)
        if res["status"] != "RESOLVED":
            raise ValueError(f"security_resolution_{res['status']}:{stock_id}")
        sec = res["security"]
        cm = su.security_cost_model(sec)
        bundle = fa.fetch_stock_bundle(sec["stock_id"], days=400)
        out = pe.evaluate_holding_actions(
            bundle["df"], avg_cost=avg_cost, shares=shares, cash_twd=cash_twd,
            cost_model=cm, horizon_days=horizon_days,
        )
        return {"security": sec, "evaluation": out}

    @mcp.tool()
    def finance_compare_securities(stock_ids: list[str], horizon_days: int = 20) -> dict:
        """Compare multiple TWSE/TPEx stocks and ETFs under consistent horizon and statutory costs."""
        rows, failed = [], []
        for q in stock_ids[:25]:
            try:
                res = sec_master.resolve(q)
                if res["status"] != "RESOLVED":
                    failed.append({"query": q, "reason": res["status"]})
                    continue
                sec = res["security"]
                cm = su.security_cost_model(sec)
                bundle = fa.fetch_stock_bundle(sec["stock_id"], days=400)
                rows.append(pe.summarize_security_metrics(bundle["df"], sec, cost_model=cm, horizon_days=horizon_days))
            except Exception as exc:
                failed.append({"query": q, "reason": f"{type(exc).__name__}:{str(exc)[:100]}"})
        return {"horizon_days": horizon_days, "securities": rows, "failed": failed}

    return mcp


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-dir", default="/home/augustine/openbot-sandbox/finance_state")
    args = ap.parse_args()
    server(args.state_dir).run(transport="stdio")


if __name__ == "__main__":
    main()
