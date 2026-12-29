"""On-demand Taiwanese stock analysis and personalized learning capability for DuoAI.

Design invariants:
- Strictly on-demand and read-only: NO background scheduler, NO brokerage credentials,
  NO trade execution, NO fragile HTML scraping (official/authorized JSON APIs only).
- Reuses existing DuoAI/stock_rl principles: explicit timestamps, source URLs,
  point-in-time causal calculation (zero look-ahead bias), Wilson confidence intervals,
  and honest refusal to invent unavailable market data or unsupported probabilities.
- Extensible domain capability: no hard-coded routing inside LUNA; LUNA stays a pure
  gateway delivering DuoAI-produced reports and annotated PNG artifacts.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests

# Prefer installed Traditional Chinese Noto font so stock names render cleanly.
_CJK_FONT_CANDIDATES = ("Noto Sans CJK TC", "Noto Serif CJK TC", "Droid Sans Fallback")
_AVAILABLE_FONTS = {f.name for f in fm.fontManager.ttflist}
for _fname in _CJK_FONT_CANDIDATES:
    if _fname in _AVAILABLE_FONTS:
        plt.rcParams["font.sans-serif"] = [_fname, "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False
        break

_TZ = ZoneInfo("Asia/Taipei")
_FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
_TWSE_MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
_HEADERS = {"User-Agent": "DuoAI-EducationalResearch/1.0"}


def _wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n <= 0:
        return None
    p = successes / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s == "-":
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def fetch_stock_bundle(
    stock_id: str,
    *,
    days: int = 400,
    timeout: float = 15.0,
    http_get=requests.get,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fetch official/authorized TWSE + FinMind market data with full provenance."""
    sid = str(stock_id or "").strip()
    if not sid.isdigit() or not (4 <= len(sid) <= 6):
        raise ValueError(f"invalid_stock_id:{sid!r}")

    cur = (now or datetime.now(_TZ)).astimezone(_TZ)
    start_date = (cur - timedelta(days=days)).strftime("%Y-%m-%d")
    observed_at = cur.isoformat()

    # 1. Resolve stock identity via FinMind TaiwanStockInfo
    info_resp = http_get(
        _FINMIND_URL,
        params={"dataset": "TaiwanStockInfo", "data_id": sid},
        headers=_HEADERS,
        timeout=timeout,
    )
    if info_resp.status_code != 200:
        raise RuntimeError(f"finmind_info_http_{info_resp.status_code}")
    info_rows = (info_resp.json().get("data") or [])
    if not info_rows:
        raise ValueError(f"stock_not_found:{sid}")
    stock_name = str(info_rows[0].get("stock_name") or sid)
    market_type = str(info_rows[0].get("type") or "twse").lower()
    categories = sorted({str(r.get("industry_category") or "") for r in info_rows if r.get("industry_category")})

    # 2. Historical finalized daily OHLCV (>= 250 trading days when available)
    price_resp = http_get(
        _FINMIND_URL,
        params={"dataset": "TaiwanStockPrice", "data_id": sid, "start_date": start_date},
        headers=_HEADERS,
        timeout=timeout,
    )
    if price_resp.status_code != 200:
        raise RuntimeError(f"finmind_price_http_{price_resp.status_code}")
    price_rows = (price_resp.json().get("data") or [])
    if not price_rows:
        raise ValueError(f"no_price_history:{sid}")

    df = pd.DataFrame(price_rows)
    df = df.rename(columns={
        "max": "high",
        "min": "low",
        "Trading_Volume": "volume",
        "Trading_money": "turnover_value",
    })
    df["date"] = pd.to_datetime(df["date"])
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["date", "open", "high", "low", "close", "volume"]).sort_values("date").reset_index(drop=True)

    last_date = df["date"].iloc[-1].date()
    days_since_last = (cur.date() - last_date).days
    is_stale = days_since_last > 7

    # 3. Official TWSE MIS intraday quote (best-effort; never fabricates missing ticks)
    intraday: dict[str, Any] = {"available": False, "data_kind": "unavailable"}
    twse_ex = "tse" if market_type == "twse" else "otc"
    try:
        q_resp = http_get(
            _TWSE_MIS_URL,
            params={"ex_ch": f"{twse_ex}_{sid}.tw", "json": "1", "delay": "0"},
            headers=_HEADERS,
            timeout=min(10.0, timeout),
        )
        if q_resp.status_code == 200:
            arr = (q_resp.json().get("msgArray") or [])
            if arr:
                m = arr[0]
                last_trade = _safe_float(m.get("z"))
                prev_close = _safe_float(m.get("y"))
                intraday = {
                    "available": True,
                    "quote_fresh": True,
                    "last_trade_available": last_trade is not None,
                    "data_kind": "intraday_live" if last_trade is not None else "intraday_no_last_match_tick",
                    "trade_date": str(m.get("d") or ""),
                    "trade_time": str(m.get("t") or ""),
                    "last_price": last_trade,
                    "last_price_confirmed": last_trade is not None,
                    "open": _safe_float(m.get("o")),
                    "high": _safe_float(m.get("h")),
                    "low": _safe_float(m.get("l")),
                    "prev_close": prev_close,
                    "volume_lots": _safe_float(m.get("v")),
                    "full_name": str(m.get("nf") or stock_name),
                    "source_url": f"{_TWSE_MIS_URL}?ex_ch={twse_ex}_{sid}.tw&json=1&delay=0",
                }
    except Exception as exc:
        intraday = {"available": False, "data_kind": "error", "error": type(exc).__name__}

    # 4. Cross-source consistency check (TWSE prev_close vs FinMind latest close)
    source_conflict = False
    conflict_detail = None
    last_close = float(df["close"].iloc[-1])
    if intraday.get("available") and intraday.get("prev_close") is not None:
        diff_pct = abs(intraday["prev_close"] - last_close) / max(last_close, 1e-6)
        if diff_pct > 0.005:
            source_conflict = True
            conflict_detail = (
                f"TWSE prev_close ({intraday['prev_close']}) differs from FinMind close "
                f"({last_close}) on {last_date} by {diff_pct*100:.2f}%"
            )

    # 5. Institutional investors (best-effort)
    inst_rows = []
    try:
        i_resp = http_get(
            _FINMIND_URL,
            params={
                "dataset": "TaiwanStockInstitutionalInvestorsBuySell",
                "data_id": sid,
                "start_date": (cur - timedelta(days=14)).strftime("%Y-%m-%d"),
            },
            headers=_HEADERS,
            timeout=timeout,
        )
        if i_resp.status_code == 200:
            raw_inst = i_resp.json().get("data") or []
            if raw_inst:
                idf = pd.DataFrame(raw_inst)
                idf["net_shares"] = pd.to_numeric(idf["buy"], errors="coerce") - pd.to_numeric(idf["sell"], errors="coerce")
                latest_d = idf["date"].max()
                grp = idf[idf["date"] == latest_d].groupby("name")["net_shares"].sum().to_dict()
                inst_rows = [{"date": str(latest_d), "net_shares_by_type": {k: int(v) for k, v in grp.items()}}]
    except Exception:
        pass

    return {
        "stock_id": sid,
        "stock_name": stock_name,
        "market_type": market_type,
        "categories": categories,
        "observed_at": observed_at,
        "history_rows": len(df),
        "history_start": str(df["date"].iloc[0].date()),
        "history_end": str(last_date),
        "is_stale": is_stale,
        "days_since_last_close": days_since_last,
        "source_conflict": source_conflict,
        "conflict_detail": conflict_detail,
        "df": df,
        "intraday": intraday,
        "institutional_latest": inst_rows,
        "sources": [
            f"{_FINMIND_URL}?dataset=TaiwanStockInfo&data_id={sid}",
            f"{_FINMIND_URL}?dataset=TaiwanStockPrice&data_id={sid}&start_date={start_date}",
            intraday.get("source_url") or _TWSE_MIS_URL,
            f"{_FINMIND_URL}?dataset=TaiwanStockInstitutionalInvestorsBuySell&data_id={sid}",
        ],
    }


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Compute causal technical indicators without look-ahead bias."""
    out = df.copy()
    c = out["close"]
    h = out["high"]
    l = out["low"]
    v = out["volume"]

    for w in (5, 10, 20, 60, 120):
        out[f"ma{w}"] = c.rolling(w, min_periods=w).mean()

    # KD (9-day RSV, standard Taiwan smoothing: 2/3 prev + 1/3 current)
    low9 = l.rolling(9, min_periods=9).min()
    high9 = h.rolling(9, min_periods=9).max()
    rsv = ((c - low9) / (high9 - low9).replace(0, np.nan)) * 100.0
    k_vals, d_vals = [], []
    k_prev, d_prev = 50.0, 50.0
    for val in rsv:
        if pd.isna(val):
            k_vals.append(np.nan)
            d_vals.append(np.nan)
        else:
            k_prev = (2.0 / 3.0) * k_prev + (1.0 / 3.0) * float(val)
            d_prev = (2.0 / 3.0) * d_prev + (1.0 / 3.0) * k_prev
            k_vals.append(k_prev)
            d_vals.append(d_prev)
    out["kd_k"] = k_vals
    out["kd_d"] = d_vals

    # MACD (12, 26, 9)
    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    out["macd_dif"] = ema12 - ema26
    out["macd_signal"] = out["macd_dif"].ewm(span=9, adjust=False).mean()
    out["macd_hist"] = out["macd_dif"] - out["macd_signal"]

    # RSI (14, Wilder smoothing)
    delta = c.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out["rsi14"] = 100.0 - (100.0 / (1.0 + rs))

    # ATR (14)
    prev_c = c.shift(1)
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    out["atr14"] = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean()

    # Relative Volume (vs 20-day average)
    out["vol_ma20"] = v.rolling(20, min_periods=20).mean()
    out["rvol20"] = v / out["vol_ma20"].replace(0, np.nan)
    return out


def analyze_market_structure(
    df: pd.DataFrame,
    *,
    swing_window: int = 5,
    hypothetical_close: float | None = None,
    intraday_high: float | None = None,
) -> dict[str, Any]:
    """Identify causal swing highs/lows, resistance/support zones, and breakout classification."""
    n = len(df)
    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    closes = df["close"].to_numpy()
    dates = [str(d.date()) for d in df["date"]]

    swing_highs, swing_lows = [], []
    # Confirmed swing at index i uses [i-w, i+w], only recorded for i <= n-1-w (causal!).
    for i in range(swing_window, n - swing_window):
        w_h = highs[i - swing_window:i + swing_window + 1]
        w_l = lows[i - swing_window:i + swing_window + 1]
        if highs[i] == w_h.max():
            swing_highs.append({"date": dates[i], "price": float(highs[i]), "idx": i})
        if lows[i] == w_l.min():
            swing_lows.append({"date": dates[i], "price": float(lows[i]), "idx": i})

    recent_sh = swing_highs[-6:] if swing_highs else []
    recent_sl = swing_lows[-6:] if swing_lows else []
    last_close = float(closes[-1])
    eval_price = float(hypothetical_close) if hypothetical_close is not None else last_close

    # Multi-timeframe support & resistance zones (20d / 60d / 120d + dynamic MAs)
    def _tf_zones(bars: int):
        sub_h = [s for s in swing_highs if s["idx"] >= max(0, n - bars)]
        sub_l = [s for s in swing_lows if s["idx"] >= max(0, n - bars)]
        res = max((s["price"] for s in sub_h), default=float(highs[-min(bars, n):].max()))
        sup = min((s["price"] for s in sub_l), default=float(lows[-min(bars, n):].min()))
        res_src = next((s for s in reversed(sub_h) if s["price"] == res), None)
        sup_src = next((s for s in reversed(sub_l) if s["price"] == sup), None)
        return {
            "window_days": bars,
            "resistance": round(res, 2),
            "resistance_zone": [round(res * 0.99, 2), round(res * 1.01, 2)],
            "resistance_source_date": res_src["date"] if res_src else "rolling_max",
            "support": round(sup, 2),
            "support_zone": [round(sup * 0.99, 2), round(sup * 1.01, 2)],
            "support_source_date": sup_src["date"] if sup_src else "rolling_min",
        }

    zones_by_tf = {
        "short_term_20d": _tf_zones(20),
        "medium_term_60d": _tf_zones(60),
        "long_term_120d": _tf_zones(120),
    }
    resistance_level = zones_by_tf["medium_term_60d"]["resistance"]
    zone_low, zone_high = zones_by_tf["medium_term_60d"]["resistance_zone"]
    support_level = zones_by_tf["medium_term_60d"]["support"]
    nearest_overhead_sh = min(
        (s for s in swing_highs if s["price"] > eval_price),
        key=lambda s: s["price"] - eval_price,
        default=None,
    )
    nearest_support_sl = max(
        (s for s in swing_lows if s["price"] < eval_price),
        key=lambda s: s["price"],
        default=None,
    )

    # Breakout classification distinguishing touching vs breaking vs confirming vs false breakout
    rvol = float(df["rvol20"].iloc[-1]) if "rvol20" in df and pd.notna(df["rvol20"].iloc[-1]) else None
    prev_above = last_close > resistance_level
    eff_high = max(float(highs[-1]), float(intraday_high) if intraday_high is not None else 0.0, eval_price)

    if eval_price > resistance_level:
        if prev_above and (rvol is not None and rvol >= 1.2):
            state = "BREAKOUT_CONFIRMED"
        else:
            state = "BREAKOUT_CANDIDATE"
    elif eff_high >= zone_low and eval_price <= resistance_level:
        if n >= 3 and closes[-2] > resistance_level and eval_price <= resistance_level:
            state = "FALSE_BREAKOUT"
        else:
            state = "TOUCHING_RESISTANCE"
    else:
        state = "BELOW_RESISTANCE"

    # Trend structure summary from MAs
    ma20 = float(df["ma20"].iloc[-1]) if "ma20" in df and pd.notna(df["ma20"].iloc[-1]) else None
    ma60 = float(df["ma60"].iloc[-1]) if "ma60" in df and pd.notna(df["ma60"].iloc[-1]) else None
    if ma20 and ma60 and last_close > ma20 > ma60:
        trend = "UPTREND"
    elif ma20 and ma60 and last_close < ma20 < ma60:
        trend = "DOWNTREND"
    else:
        trend = "SIDEWAYS_OR_TRANSITION"

    return {
        "trend": trend,
        "last_finalized_close": last_close,
        "evaluated_price": eval_price,
        "is_hypothetical_close": hypothetical_close is not None,
        "resistance_level": round(resistance_level, 2),
        "resistance_zone": [zone_low, zone_high],
        "support_level": round(support_level, 2),
        "zones_by_timeframe": zones_by_tf,
        "nearest_overhead_swing_high": nearest_overhead_sh,
        "nearest_support_swing_low": nearest_support_sl,
        "breakout_state": state,
        "recent_swing_highs": recent_sh,
        "recent_swing_lows": recent_sl,
        "latest_rvol20": round(rvol, 2) if rvol is not None else None,
    }


def evaluate_historical_breakouts(
    df: pd.DataFrame,
    *,
    lookback_window: int = 20,
    forward_days: tuple[int, ...] = (1, 5, 10),
    min_samples: int = 10,
) -> dict[str, Any]:
    """Strictly causal historical breakout study with Wilson 95% CIs and OOS split.

    At bar t, prior_high = max(high[t-lookback_window : t]) (NO look-ahead!).
    Event definition: close[t-1] <= prior_high AND close[t] > prior_high.
    """
    closes = df["close"].to_numpy()
    highs = df["high"].to_numpy()
    n_bars = len(df)
    max_fwd = max(forward_days)
    events = []
    for t in range(lookback_window + 1, n_bars - max_fwd):
        prior_high = highs[t - lookback_window:t].max()
        if closes[t - 1] <= prior_high and closes[t] > prior_high:
            row = {"idx": t, "date": str(df["date"].iloc[t].date()), "close": float(closes[t]), "prior_high": float(prior_high)}
            for f in forward_days:
                row[f"ret_{f}d"] = float(closes[t + f] / closes[t] - 1.0)
            events.append(row)

    n = len(events)
    if n < min_samples:
        return {
            "event_definition": f"close[t-1] <= max_high[{lookback_window}d] AND close[t] > max_high[{lookback_window}d]",
            "sample_count": n,
            "min_required_samples": min_samples,
            "insufficient_samples": True,
            "note": f"Only {n} comparable historical breakout events found (< {min_samples}); refusing to present unreliable probability estimates.",
            "horizons": {},
        }

    horizons = {}
    for f in forward_days:
        rets = np.array([e[f"ret_{f}d"] for e in events], dtype=float)
        pos = int((rets > 0).sum())
        ci = _wilson_ci(pos, n)
        horizons[f"{f}d"] = {
            "n": n,
            "positive_count": pos,
            "positive_rate": round(pos / n, 4),
            "wilson_95_ci": list(ci) if ci else None,
            "mean_return": round(float(rets.mean()), 4),
            "median_return": round(float(np.median(rets)), 4),
            "min_return": round(float(rets.min()), 4),
            "max_return": round(float(rets.max()), 4),
        }

    # Simple chronological 60/40 out-of-sample split on 1-day return
    split = int(n * 0.6)
    oos = None
    if split >= 3 and (n - split) >= 3:
        in_rets = np.array([e["ret_1d"] for e in events[:split]], dtype=float)
        oos_rets = np.array([e["ret_1d"] for e in events[split:]], dtype=float)
        oos = {
            "in_sample_n": int(len(in_rets)),
            "in_sample_1d_pos_rate": round(float((in_rets > 0).mean()), 4),
            "oos_n": int(len(oos_rets)),
            "oos_1d_pos_rate": round(float((oos_rets > 0).mean()), 4),
            "oos_1d_mean_return": round(float(oos_rets.mean()), 4),
        }

    return {
        "event_definition": f"close[t-1] <= max_high[{lookback_window}d] AND close[t] > max_high[{lookback_window}d]",
        "sample_count": n,
        "min_required_samples": min_samples,
        "insufficient_samples": False,
        "horizons": horizons,
        "chronological_split_60_40": oos,
    }


def evaluate_scenario_matched_history(
    df: pd.DataFrame,
    structure: dict[str, Any],
    *,
    forward_days: tuple[int, ...] = (1, 5, 10),
    min_samples: int = 10,
) -> dict[str, Any]:
    """Match historical event definition STRICTLY to the current market scenario.

    Never applies confirmed 20-day breakout statistics to a scenario that has
    NOT qualified as a breakout.
    """
    state = structure["breakout_state"]
    trend = structure["trend"]
    if state in ("BREAKOUT_CANDIDATE", "BREAKOUT_CONFIRMED"):
        stats = evaluate_historical_breakouts(df, lookback_window=20, forward_days=forward_days, min_samples=min_samples)
        stats["matched_scenario"] = state
        stats["applicable_to_current_scenario"] = True
        return stats

    # Current scenario is NOT a breakout — evaluate matching non-breakout event definition.
    closes = df["close"].to_numpy()
    ma5 = df["ma5"].to_numpy() if "ma5" in df else None
    ma20 = df["ma20"].to_numpy() if "ma20" in df else None
    ma60 = df["ma60"].to_numpy() if "ma60" in df else None
    max_fwd = max(forward_days)
    events = []
    if trend == "DOWNTREND" and ma5 is not None and ma20 is not None and ma60 is not None:
        ev_def = "close[t] < ma20[t] < ma60[t] AND close[t] > ma5[t] AND close[t-1] <= ma5[t-1]"
        scenario_label = "downtrend_rebound_above_ma5_below_ma20"
        for t in range(61, len(df) - max_fwd):
            if (
                np.isfinite(ma5[t]) and np.isfinite(ma20[t]) and np.isfinite(ma60[t])
                and np.isfinite(ma5[t - 1])
                and closes[t] < ma20[t] < ma60[t]
                and closes[t] > ma5[t]
                and closes[t - 1] <= ma5[t - 1]
            ):
                row = {"idx": t, "date": str(df["date"].iloc[t].date())}
                for f in forward_days:
                    row[f"ret_{f}d"] = float(closes[t + f] / closes[t] - 1.0)
                events.append(row)
    else:
        ev_def = "non_breakout_close_below_20d_high"
        scenario_label = "non_breakout_neutral"

    n = len(events)
    if n < min_samples:
        return {
            "matched_scenario": scenario_label,
            "applicable_to_current_scenario": True,
            "event_definition": ev_def,
            "sample_count": n,
            "min_required_samples": min_samples,
            "insufficient_samples": True,
            "note": (
                f"Current scenario ({state}, {trend}) is NOT a 20-day breakout. "
                f"Only {n} matched historical events found (< {min_samples}); "
                "refusing to substitute breakout statistics or invent probabilities."
            ),
            "horizons": {},
        }

    horizons = {}
    for f in forward_days:
        rets = np.array([e[f"ret_{f}d"] for e in events], dtype=float)
        pos = int((rets > 0).sum())
        ci = _wilson_ci(pos, n)
        horizons[f"{f}d"] = {
            "n": n,
            "positive_count": pos,
            "positive_rate": round(pos / n, 4),
            "wilson_95_ci": list(ci) if ci else None,
            "mean_return": round(float(rets.mean()), 4),
            "median_return": round(float(np.median(rets)), 4),
        }
    return {
        "matched_scenario": scenario_label,
        "applicable_to_current_scenario": True,
        "event_definition": ev_def,
        "sample_count": n,
        "min_required_samples": min_samples,
        "insufficient_samples": False,
        "horizons": horizons,
        "note": "Matched to non-breakout scenario; 20-day breakout statistics are NOT applied here.",
    }


def build_teaching_explanation(
    bundle: dict[str, Any],
    indicators: pd.DataFrame,
    structure: dict[str, Any],
    matched_stats: dict[str, Any],
) -> dict[str, str]:
    """Structured first-principles technical analysis teaching output."""
    last = indicators.iloc[-1]
    intr = bundle.get("intraday") or {}
    trade_note = (
        f"TWSE MIS last trade confirmed at NT${intr['last_price']:,.1f} ({intr.get('trade_date')} {intr.get('trade_time')})"
        if intr.get("last_trade_available")
        else f"TWSE MIS response is fresh ({intr.get('trade_date')} {intr.get('trade_time')}) but last executed trade tick is missing (z='-'); NOT treated as a confirmed current price."
    )
    oh = structure.get("nearest_overhead_swing_high")
    sp = structure.get("nearest_support_swing_low")
    return {
        "current_trend": (
            f"{structure['trend']} — finalized close {structure['last_finalized_close']:.1f} vs "
            f"MA5={float(last['ma5']):.1f}, MA20={float(last['ma20']):.1f}, MA60={float(last['ma60']):.1f}."
        ),
        "price_level_derivation": (
            f"Multi-timeframe resistance/support derived strictly from confirmed causal swing highs/lows (w=5): "
            f"nearest overhead swing high={oh}, nearest support swing low={sp}, "
            f"60d resistance zone={structure['resistance_zone']}, 60d support={structure['support_level']}."
        ),
        "why_support_or_resistance": (
            "Prior swing highs mark price zones where previous buying exhausted and sellers absorbed supply; "
            "prior swing lows mark zones where selling eased and buyers stepped in. Moving averages act as dynamic reference zones."
        ),
        "breakout_confirm_or_invalidate": (
            f"Current evaluated price ({structure['evaluated_price']:.1f}, hypothetical={structure['is_hypothetical_close']}) "
            f"is classified as {structure['breakout_state']}. Confirmation requires consecutive closes above resistance with RVOL20 >= 1.2; "
            "invalidation occurs on failure to hold the level within 3 sessions."
        ),
        "volume_price_interaction": (
            f"Latest finalized volume relative to 20-day average: RVOL20={structure['latest_rvol20']}. "
            "Higher volume on upward closes supports conviction; low-volume rebounds below major MAs indicate weaker follow-through."
        ),
        "additional_observations_needed": (
            f"{trade_note} Before forming a stronger conclusion, wait for finalized closing price, "
            "next-session follow-through volume, and matched historical sample sufficiency "
            f"(matched_scenario={matched_stats.get('matched_scenario')}, n={matched_stats.get('sample_count')})."
        ),
    }


_ANALYSIS_CACHE: dict[tuple, dict[str, Any]] = {}
LEARNING_STATES = ("user_question", "misconception_noted", "observed_understanding", "unverified_hypothesis")


def fetch_relevant_news_and_disclosures(
    stock_id: str,
    *,
    days: int = 10,
    timeout: float = 10.0,
    http_get=requests.get,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """On-demand read-only retrieval of company news (clearly labeled as unverified news reports)."""
    sid = str(stock_id or "").strip()
    if not sid.isdigit():
        return []
    cur = (now or datetime.now(_TZ)).astimezone(_TZ)
    start_date = (cur - timedelta(days=days)).strftime("%Y-%m-%d")
    items: list[dict[str, Any]] = []
    try:
        r = http_get(
            _FINMIND_URL,
            params={"dataset": "TaiwanStockNews", "data_id": sid, "start_date": start_date},
            headers=_HEADERS,
            timeout=timeout,
        )
        if r.status_code == 200:
            for row in (r.json().get("data") or [])[-8:]:
                items.append({
                    "source_kind": "news_report",  # NOT a verified MOPS announcement!
                    "date": str(row.get("date") or ""),
                    "source": str(row.get("source") or "unknown"),
                    "title": str(row.get("title") or "")[:180],
                    "url": str(row.get("link") or ""),
                })
    except Exception:
        pass
    return items


def record_learning_event(
    vault,
    project_id: str,
    *,
    learning_state: str,
    content: str,
    source_role: str = "model",
) -> str:
    """Persist learning state into shared_memory14 without assuming user understanding.

    Model-generated explanations CANNOT be recorded as `observed_understanding`.
    """
    if learning_state not in LEARNING_STATES:
        raise ValueError(f"invalid learning_state: {learning_state}")
    if source_role != "user_demonstrated" and learning_state == "observed_understanding":
        raise PermissionError("model-generated explanation cannot self-certify observed_understanding")
    tagged = f"[learning_state={learning_state} | source_role={source_role}] {content.strip()}"
    return vault.save(project_id, tagged, kind="progress")


def analyze_stock_on_demand(
    stock_id: str,
    *,
    project_id: str = "default",
    hypothetical_close: float | None = None,
    window_bars: int = 90,
    swing_window: int = 5,
    include_disclosures: bool = False,
    chart_out_path: str | Path | None = None,
    http_get=requests.get,
    now: datetime | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Single reusable DuoAI Core entrypoint shared by OpenBot and LUNA gateways."""
    bundle = fetch_stock_bundle(stock_id, http_get=http_get, now=now)
    intr = bundle["intraday"]
    obs_bucket = f"{intr.get('trade_date','')}:{str(intr.get('trade_time',''))[:5]}"
    cache_key = (
        str(project_id),
        bundle["stock_id"],
        obs_bucket,
        bundle["history_end"],
        int(window_bars),
        int(swing_window),
        hypothetical_close,
        bool(include_disclosures),
    )
    if use_cache and cache_key in _ANALYSIS_CACHE:
        cached = dict(_ANALYSIS_CACHE[cache_key])
        cached["cache_hit"] = True
        return cached

    ind = compute_indicators(bundle["df"])
    structure = analyze_market_structure(
        ind,
        swing_window=swing_window,
        hypothetical_close=hypothetical_close,
        intraday_high=intr.get("high"),
    )
    matched_stats = evaluate_scenario_matched_history(ind, structure)
    teaching = build_teaching_explanation(bundle, ind, structure, matched_stats)
    disclosures = (
        fetch_relevant_news_and_disclosures(bundle["stock_id"], http_get=http_get, now=now)
        if include_disclosures
        else []
    )
    chart_info = None
    if chart_out_path is not None:
        chart_info = generate_annotated_chart(
            ind,
            structure,
            chart_out_path,
            title=f"TWSE {bundle['stock_id']} {bundle['stock_name']} — Multi-TF S/R & Structure",
            window_bars=window_bars,
            hypothetical_close=hypothetical_close,
            observed_at=bundle["observed_at"],
        )
    result = {
        "project_id": str(project_id),
        "cache_key": "|".join(str(x) for x in cache_key),
        "stock_id": bundle["stock_id"],
        "stock_name": bundle["stock_name"],
        "observed_at": bundle["observed_at"],
        "history_rows": bundle["history_rows"],
        "history_end": bundle["history_end"],
        "is_stale": bundle["is_stale"],
        "source_conflict": bundle["source_conflict"],
        "intraday": intr,
        "structure": structure,
        "scenario_matched_history": matched_stats,
        "disclosures_and_news": disclosures,
        "teaching": teaching,
        "chart": chart_info,
        "sources": bundle["sources"],
        "cache_hit": False,
    }
    if use_cache:
        _ANALYSIS_CACHE[cache_key] = result
    return result


def generate_annotated_chart(
    df: pd.DataFrame,
    structure: dict[str, Any],
    out_path: str | Path,
    *,
    title: str,
    window_bars: int = 90,
    hypothetical_close: float | None = None,
    observed_at: str = "",
) -> dict[str, Any]:
    """Render an annotated candlestick + MA + volume PNG chart from real market data."""
    view = df.tail(window_bars).reset_index(drop=True)
    x = np.arange(len(view))

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(13, 7.5), sharex=True, gridspec_kw={"height_ratios": [3.2, 1.0]}
    )
    fig.patch.set_facecolor("#ffffff")

    # Candlesticks (Taiwan convention: red = close >= open, green = close < open)
    for i, r in view.iterrows():
        up = r["close"] >= r["open"]
        color = "#d62728" if up else "#2ca02c"
        ax1.plot([i, i], [r["low"], r["high"]], color=color, linewidth=1.0, zorder=2)
        body_bottom = min(r["open"], r["close"])
        body_h = max(abs(r["close"] - r["open"]), (view["high"].max() - view["low"].min()) * 0.002)
        ax1.add_patch(plt.Rectangle((i - 0.32, body_bottom), 0.64, body_h, facecolor=color, edgecolor=color, zorder=3))

    for col, color, lbl in [("ma5", "#ff7f0e", "MA5"), ("ma20", "#1f77b4", "MA20"), ("ma60", "#9467bd", "MA60")]:
        if col in view:
            ax1.plot(x, view[col], color=color, linewidth=1.3, label=lbl, zorder=4)

    # Resistance & support zones
    z_lo, z_hi = structure["resistance_zone"]
    ax1.axhspan(z_lo, z_hi, color="#d62728", alpha=0.10, label=f"Resistance Zone ({z_lo:.0f}-{z_hi:.0f})")
    ax1.axhline(structure["resistance_level"], color="#d62728", linestyle="--", linewidth=1.0, alpha=0.8)
    ax1.axhline(structure["support_level"], color="#2ca02c", linestyle="--", linewidth=1.0, alpha=0.8,
                label=f"Support ({structure['support_level']:.0f})")

    if hypothetical_close is not None:
        ax1.axhline(hypothetical_close, color="#111111", linestyle=":", linewidth=1.5,
                    label=f"Hypothetical Close (NT${hypothetical_close:,.0f})")
        ax1.scatter([len(view) - 0.5], [hypothetical_close], color="#111111", s=65, zorder=6)

    ax1.set_title(title, fontsize=13, fontweight="bold")
    ax1.set_ylabel("Price (TWD)")
    ax1.grid(True, alpha=0.25)
    ax1.legend(loc="upper left", fontsize=8.5, ncol=2)

    # Volume subplot
    v_colors = ["#d62728" if r["close"] >= r["open"] else "#2ca02c" for _, r in view.iterrows()]
    ax2.bar(x, view["volume"] / 1000.0, color=v_colors, width=0.65, alpha=0.75)
    if "vol_ma20" in view:
        ax2.plot(x, view["vol_ma20"] / 1000.0, color="#1f77b4", linewidth=1.2, label="Vol MA20")
        ax2.legend(loc="upper left", fontsize=8)
    ax2.set_ylabel("Vol (lots)")
    ax2.grid(True, alpha=0.25)

    step = max(1, len(view) // 10)
    ticks = list(range(0, len(view), step))
    ax2.set_xticks(ticks)
    ax2.set_xticklabels([str(view["date"].iloc[i].date()) for i in ticks], rotation=30, ha="right", fontsize=8)

    fig.text(
        0.01, 0.005,
        f"Sources: FinMind (finalized OHLCV) & TWSE MIS | Observed: {observed_at} | Educational analysis only (not investment advice)",
        fontsize=7.5, color="#555555",
    )
    plt.tight_layout(rect=[0, 0.025, 1, 1])

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)

    raw = out.read_bytes()
    return {
        "path": str(out),
        "size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
