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
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests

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
                    "data_kind": "intraday_live" if last_trade is not None else "intraday_no_last_match_tick",
                    "trade_date": str(m.get("d") or ""),
                    "trade_time": str(m.get("t") or ""),
                    "last_price": last_trade,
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

    # Primary resistance = highest confirmed swing high in last 60 bars (fallback max high)
    look_sh = [s["price"] for s in swing_highs if s["idx"] >= max(0, n - 60)]
    resistance_level = max(look_sh) if look_sh else float(highs[-min(60, n):-1].max() if n > 1 else highs[-1])
    zone_low = round(resistance_level * 0.99, 2)
    zone_high = round(resistance_level * 1.01, 2)

    look_sl = [s["price"] for s in swing_lows if s["idx"] >= max(0, n - 60)]
    support_level = min(look_sl) if look_sl else float(lows[-min(60, n):].min())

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
