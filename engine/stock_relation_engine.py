"""MP-Gated Stock — Point-in-Time Interpretable Stock Relationship Engine (Phase 1).

Inspired by MP-GatedGCN-RL asymmetric edge-gated message passing, this module computes
strictly causal (`date <= cutoff_date`) stock relationships over a representative
TWSE/TPEx universe using a `0050` ETF market proxy.

Design invariants (see DATA_CONTRACT.md & RELATION_ENGINE_SPEC.md):
- Zero look-ahead bias: every DataFrame is sliced to `date <= cutoff_date` first.
- Zero target leakage: `target_id` is strictly excluded from its own peer benchmark.
- Missing-data awareness: no forward-filling of returns; every edge exposes
  `n_overlap_days` and `confidence = min(1.0, n_overlap_days / window)`.
- Honest liquidity proxy: `liquidity_value_weight` uses trailing 20-session median
  `turnover_value` (`Trading_money`, TWD) because free FinMind daily endpoints do not
  provide historical float-adjusted market capitalization.
- Strict separation of edge provenance: `official_classification`,
  `documented_supply_chain`, and `statistical_correlation`.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch
import numpy as np
import pandas as pd
import requests

# Configure Traditional Chinese font
_CJK_FONT_CANDIDATES = ("Noto Sans CJK TC", "Noto Serif CJK TC", "Droid Sans Fallback")
_AVAILABLE_FONTS = {f.name for f in fm.fontManager.ttflist}
for _fname in _CJK_FONT_CANDIDATES:
    if _fname in _AVAILABLE_FONTS:
        plt.rcParams["font.sans-serif"] = [_fname, "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False
        break

_TZ = ZoneInfo("Asia/Taipei")
_FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
_HEADERS = {"User-Agent": "DuoAI-MPGatedStock-Research/1.0"}

MARKET_PROXY = "0050"

# 30 representative TWSE/TPEx stocks across 5 major sectors
DEFAULT_UNIVERSE: list[str] = [
    # Semiconductors (7)
    "2330", "2454", "3711", "3034", "2303", "5347", "6488",
    # AI Servers / Thermal / PCB / ODM / Power (9)
    "3017", "3324", "2382", "3231", "2317", "6669", "2308", "2357", "3037",
    # Optics / Networking (3)
    "3008", "2345", "4908",
    # Financials (5)
    "2881", "2882", "2891", "2886", "2884",
    # Traditional / Shipping / Telecom (6)
    "1301", "2002", "2603", "2609", "1216", "2412",
]

# Manually documented thematic/supply-chain links (distinct from statistical edges)
DOCUMENTED_SUPPLY_CHAIN_EDGES: list[dict[str, str]] = [
    {"src": "2330", "dst": "3711", "relation": "晶圓代工-封測上游", "source_kind": "documented_supply_chain"},
    {"src": "2330", "dst": "2454", "relation": "晶圓代工-IC設計", "source_kind": "documented_supply_chain"},
    {"src": "2330", "dst": "3017", "relation": "AI晶片-散熱生態系", "source_kind": "documented_supply_chain"},
    {"src": "2382", "dst": "3017", "relation": "AI伺服器組裝-散熱模組", "source_kind": "documented_supply_chain"},
    {"src": "3231", "dst": "3017", "relation": "AI伺服器基板/組裝-散熱", "source_kind": "documented_supply_chain"},
    {"src": "6669", "dst": "3017", "relation": "雲端伺服器-液冷/氣冷散熱", "source_kind": "documented_supply_chain"},
    {"src": "2317", "dst": "3017", "relation": "GB200機櫃組裝-散熱", "source_kind": "documented_supply_chain"},
    {"src": "2308", "dst": "3017", "relation": "AI電源與熱管理同業", "source_kind": "documented_supply_chain"},
    {"src": "3017", "dst": "3324", "relation": "高階散熱直接同業", "source_kind": "documented_supply_chain"},
    {"src": "2382", "dst": "6669", "relation": "AI伺服器ODM同業", "source_kind": "documented_supply_chain"},
    {"src": "2382", "dst": "3231", "relation": "AI伺服器ODM同業", "source_kind": "documented_supply_chain"},
    {"src": "3037", "dst": "2330", "relation": "ABF載板-先進封裝", "source_kind": "documented_supply_chain"},
    {"src": "2345", "dst": "4908", "relation": "網通/光通訊AI資料中心", "source_kind": "documented_supply_chain"},
    {"src": "2603", "dst": "2609", "relation": "貨櫃航運同業", "source_kind": "documented_supply_chain"},
    {"src": "2881", "dst": "2882", "relation": "大型壽險金控同業", "source_kind": "documented_supply_chain"},
]

THEMATIC_GROUPS: dict[str, str] = {
    "2330": "半導體", "2454": "半導體", "3711": "半導體", "3034": "半導體",
    "2303": "半導體", "5347": "半導體", "6488": "半導體",
    "3017": "AI伺服器/散熱/零組件", "3324": "AI伺服器/散熱/零組件", "2382": "AI伺服器/散熱/零組件",
    "3231": "AI伺服器/散熱/零組件", "2317": "AI伺服器/散熱/零組件", "6669": "AI伺服器/散熱/零組件",
    "2308": "AI伺服器/散熱/零組件", "2357": "AI伺服器/散熱/零組件", "3037": "AI伺服器/散熱/零組件",
    "3008": "光學/網通", "2345": "光學/網通", "4908": "光學/網通",
    "2881": "金融", "2882": "金融", "2891": "金融", "2886": "金融", "2884": "金融",
    "1301": "傳產/航運/電信", "2002": "傳產/航運/電信", "2603": "傳產/航運/電信",
    "2609": "傳產/航運/電信", "1216": "傳產/航運/電信", "2412": "傳產/航運/電信",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _normalize_price_df(raw_rows: list[dict[str, Any]], stock_id: str) -> pd.DataFrame:
    if not raw_rows:
        return pd.DataFrame(columns=["date", "stock_id", "open", "high", "low", "close", "volume", "turnover_value"])
    df = pd.DataFrame(raw_rows)
    out = pd.DataFrame({
        "date": pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d"),
        "stock_id": stock_id,
        "open": pd.to_numeric(df.get("open"), errors="coerce"),
        "high": pd.to_numeric(df.get("max"), errors="coerce"),
        "low": pd.to_numeric(df.get("min"), errors="coerce"),
        "close": pd.to_numeric(df.get("close"), errors="coerce"),
        "volume": pd.to_numeric(df.get("Trading_Volume"), errors="coerce"),
        "turnover_value": pd.to_numeric(df.get("Trading_money"), errors="coerce"),
    })
    out = out.dropna(subset=["date", "close"]).sort_values("date").drop_duplicates(subset=["date"], keep="last")
    return out.reset_index(drop=True)


def fetch_and_cache_snapshot(
    out_dir: Path,
    universe: list[str] | None = None,
    proxy_id: str = MARKET_PROXY,
    lookback_days: int = 420,
    security_master_path: Path | None = None,
    sleep_sec: float = 0.25,
) -> dict[str, Any]:
    """Fetch official FinMind daily OHLCV for universe + market proxy and save SHA-256 manifest."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    symbols = list(dict.fromkeys((universe or DEFAULT_UNIVERSE) + [proxy_id]))

    end_dt = datetime.now(_TZ).date()
    start_dt = end_dt - timedelta(days=lookback_days)
    start_str = start_dt.strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")

    # Load official security master metadata
    sec_meta: dict[str, dict[str, str]] = {}
    if security_master_path and Path(security_master_path).exists():
        raw_master = json.loads(Path(security_master_path).read_text(encoding="utf-8"))
        records = raw_master.get("records", raw_master) if isinstance(raw_master, dict) else raw_master
        if isinstance(records, dict):
            records = list(records.values())
        for r in records:
            sid = str(r.get("stock_id", "")).strip()
            if sid in symbols:
                sec_meta[sid] = {
                    "stock_id": sid,
                    "stock_name": str(r.get("stock_name", sid)),
                    "market": str(r.get("market", r.get("type", "unknown"))),
                    "industry_category": str(r.get("industry_category") or r.get("category") or "unknown"),
                    "thematic_group": THEMATIC_GROUPS.get(sid, "市場代理ETF" if sid == proxy_id else "其他"),
                    "source_kind": "official_classification",
                }

    files_manifest: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for i, sid in enumerate(symbols):
        params = {
            "dataset": "TaiwanStockPrice",
            "data_id": sid,
            "start_date": start_str,
            "end_date": end_str,
        }
        try:
            resp = requests.get(_FINMIND_URL, params=params, headers=_HEADERS, timeout=20)
            resp.raise_for_status()
            payload = resp.json()
            rows = payload.get("data", []) if isinstance(payload, dict) else []
            df = _normalize_price_df(rows, sid)
            if df.empty:
                failed.append({"stock_id": sid, "reason": "empty_data"})
                continue
            csv_path = out_dir / f"{sid}.csv"
            df.to_csv(csv_path, index=False)
            files_manifest.append({
                "stock_id": sid,
                "filename": csv_path.name,
                "rows": int(len(df)),
                "min_date": str(df["date"].iloc[0]),
                "max_date": str(df["date"].iloc[-1]),
                "sha256": sha256_file(csv_path),
            })
        except Exception as exc:
            failed.append({"stock_id": sid, "reason": f"{type(exc).__name__}: {exc}"})
        if i + 1 < len(symbols) and sleep_sec > 0:
            time.sleep(sleep_sec)

    # Ensure every fetched symbol has metadata
    for item in files_manifest:
        sid = item["stock_id"]
        if sid not in sec_meta:
            sec_meta[sid] = {
                "stock_id": sid,
                "stock_name": sid,
                "market": "unknown",
                "industry_category": "ETF" if sid == proxy_id else "unknown",
                "thematic_group": THEMATIC_GROUPS.get(sid, "市場代理ETF" if sid == proxy_id else "其他"),
                "source_kind": "fallback_missing_master",
            }

    meta_path = out_dir / "metadata.json"
    meta_path.write_text(json.dumps(sec_meta, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "snapshot_created_at": datetime.now(_TZ).isoformat(),
        "source": "FinMind TaiwanStockPrice + TaiwanStockInfo",
        "start_date": start_str,
        "end_date": end_str,
        "proxy_id": proxy_id,
        "requested_count": len(symbols),
        "fetched_count": len(files_manifest),
        "failed": failed,
        "metadata_sha256": sha256_file(meta_path),
        "files": files_manifest,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def load_snapshot(snapshot_dir: Path, verify_hashes: bool = True) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]], dict[str, Any]]:
    snapshot_dir = Path(snapshot_dir)
    manifest = json.loads((snapshot_dir / "manifest.json").read_text(encoding="utf-8"))
    meta_path = snapshot_dir / "metadata.json"
    if verify_hashes and sha256_file(meta_path) != manifest["metadata_sha256"]:
        raise ValueError("metadata.json SHA-256 mismatch")
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    bars_by_id: dict[str, pd.DataFrame] = {}
    for item in manifest["files"]:
        p = snapshot_dir / item["filename"]
        if verify_hashes and sha256_file(p) != item["sha256"]:
            raise ValueError(f"{item['filename']} SHA-256 mismatch")
        df = pd.read_csv(p, dtype={"stock_id": str, "date": str})
        bars_by_id[item["stock_id"]] = df
    return bars_by_id, metadata, manifest


def _safe_corr(x: pd.Series, y: pd.Series, min_overlap: int = 5) -> tuple[float | None, int]:
    aligned = pd.concat([x, y], axis=1).dropna()
    n = int(len(aligned))
    if n < min_overlap:
        return None, n
    xv = aligned.iloc[:, 0].to_numpy(dtype=float)
    yv = aligned.iloc[:, 1].to_numpy(dtype=float)
    if np.std(xv) < 1e-12 or np.std(yv) < 1e-12:
        return None, n
    c = float(np.corrcoef(xv, yv)[0, 1])
    if not math.isfinite(c):
        return None, n
    return round(c, 6), n


def _ols_residual(y: pd.Series, m: pd.Series, min_overlap: int = 10) -> tuple[pd.Series, float | None, int]:
    aligned = pd.concat([y, m], axis=1).dropna()
    n = int(len(aligned))
    if n < min_overlap:
        return pd.Series(dtype=float), None, n
    yv = aligned.iloc[:, 0].to_numpy(dtype=float)
    mv = aligned.iloc[:, 1].to_numpy(dtype=float)
    var_m = float(np.var(mv))
    if var_m < 1e-12:
        return pd.Series(dtype=float), None, n
    beta = float(np.cov(yv, mv, ddof=0)[0, 1] / var_m)
    alpha = float(np.mean(yv) - beta * np.mean(mv))
    resid = yv - (alpha + beta * mv)
    return pd.Series(resid, index=aligned.index), round(beta, 6), n


def _softmax(scores: dict[str, float], temperature: float = 1.0) -> dict[str, float]:
    if not scores:
        return {}
    vals = np.array(list(scores.values()), dtype=float) / max(temperature, 1e-6)
    vals = vals - np.max(vals)
    exps = np.exp(vals)
    total = float(np.sum(exps))
    if total <= 0.0 or not math.isfinite(total):
        n = len(scores)
        return {k: 1.0 / n for k in scores}
    probs = exps / total
    return {k: float(p) for k, p in zip(scores.keys(), probs)}


def _supply_chain_map(target_id: str, edges: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for e in edges:
        if e["src"] == target_id:
            out[e["dst"]] = {"direction": "target_to_peer", "relation": e["relation"], "source_kind": e["source_kind"]}
        elif e["dst"] == target_id:
            out[e["src"]] = {"direction": "peer_to_target", "relation": e["relation"], "source_kind": e["source_kind"]}
    return out


def compute_stock_relations(
    bars_by_id: dict[str, pd.DataFrame],
    metadata: dict[str, dict[str, Any]],
    cutoff_date: str,
    target_id: str,
    proxy_id: str = MARKET_PROXY,
    windows: tuple[int, ...] = (20, 60, 120),
    supply_chain_edges: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Compute strictly causal (`date <= cutoff_date`) stock relationships for `target_id`."""
    cutoff_str = str(cutoff_date)[:10]
    if target_id not in bars_by_id:
        raise KeyError(f"target_id '{target_id}' not in bars_by_id")
    if proxy_id not in bars_by_id:
        raise KeyError(f"proxy_id '{proxy_id}' not in bars_by_id")

    # 1. Strict PIT slice BEFORE any derived calculation
    pit_bars: dict[str, pd.DataFrame] = {}
    for sid, df in bars_by_id.items():
        sub = df.loc[df["date"] <= cutoff_str].sort_values("date").drop_duplicates(subset=["date"], keep="last").copy()
        if not sub.empty:
            pit_bars[sid] = sub.reset_index(drop=True)

    if target_id not in pit_bars or proxy_id not in pit_bars:
        raise ValueError(f"No PIT bars available <= {cutoff_str} for target or proxy")

    # Peer universe strictly excludes target and proxy ETF
    peers = sorted([sid for sid in pit_bars.keys() if sid != target_id and sid != proxy_id])
    if not peers:
        raise ValueError("Peer universe is empty after excluding target and market proxy")

    # 2. Build outer-aligned log-return matrix (NO forward-filling!)
    close_series = {}
    turnover_series = {}
    for sid, df in pit_bars.items():
        idx = pd.Index(df["date"], name="date")
        c = pd.Series(pd.to_numeric(df["close"], errors="coerce").to_numpy(dtype=float), index=idx)
        c = c.where(c > 0)
        close_series[sid] = c
        t = pd.Series(pd.to_numeric(df["turnover_value"], errors="coerce").to_numpy(dtype=float), index=idx)
        turnover_series[sid] = t

    closes_df = pd.DataFrame(close_series).sort_index()
    # Compute log return per stock on its own valid consecutive observations
    returns_df = np.log(closes_df / closes_df.shift(1))
    turnovers_df = pd.DataFrame(turnover_series).sort_index()
    market_ret = returns_df[proxy_id]

    primary_w = 60 if 60 in windows else windows[min(len(windows) - 1, 0)]
    sc_map = _supply_chain_map(target_id, supply_chain_edges if supply_chain_edges is not None else DOCUMENTED_SUPPLY_CHAIN_EDGES)

    # 3. Compute rolling metrics per window for every peer
    target_meta = metadata.get(target_id, {"stock_id": target_id, "stock_name": target_id, "industry_category": "unknown"})
    target_sector = target_meta.get("industry_category", "unknown")
    target_theme = target_meta.get("thematic_group", THEMATIC_GROUPS.get(target_id, "其他"))

    edges: list[dict[str, Any]] = []
    # Precompute market-residual returns for each stock per window for leader ranking
    for peer_id in peers:
        p_meta = metadata.get(peer_id, {"stock_id": peer_id, "stock_name": peer_id, "industry_category": "unknown"})
        p_sector = p_meta.get("industry_category", "unknown")
        p_theme = p_meta.get("thematic_group", THEMATIC_GROUPS.get(peer_id, "其他"))

        win_metrics: dict[str, Any] = {}
        for w in windows:
            tail_dates = returns_df.index[-w:]
            r_t = returns_df.loc[tail_dates, target_id]
            r_p = returns_df.loc[tail_dates, peer_id]
            r_m = market_ret.loc[tail_dates]

            corr, n_ov = _safe_corr(r_t, r_p, min_overlap=max(5, min(10, w // 3)))
            conf = round(min(1.0, n_ov / float(w)), 4)

            eps_t, beta_t, n_tm = _ols_residual(r_t, r_m, min_overlap=max(5, min(10, w // 3)))
            eps_p, beta_p, n_pm = _ols_residual(r_p, r_m, min_overlap=max(5, min(10, w // 3)))
            res_corr, n_res_ov = _safe_corr(eps_t, eps_p, min_overlap=max(5, min(10, w // 3)))
            res_conf = round(min(1.0, n_res_ov / float(w)), 4)

            # Directional 1-session lead-lag: corr(r_peer(t-1), r_target(t))
            ll_p_to_t, n_ll1 = _safe_corr(r_p.shift(1), r_t, min_overlap=max(5, min(10, w // 3)))
            ll_t_to_p, n_ll2 = _safe_corr(r_t.shift(1), r_p, min_overlap=max(5, min(10, w // 3)))
            net_p_to_t = None
            if ll_p_to_t is not None and ll_t_to_p is not None:
                net_p_to_t = round(ll_p_to_t - ll_t_to_p, 6)

            win_metrics[f"{w}d"] = {
                "window": w,
                "return_corr": corr,
                "n_overlap_days": n_ov,
                "confidence": conf,
                "residual_corr": res_corr,
                "residual_n_overlap_days": n_res_ov,
                "residual_confidence": res_conf,
                "lead_lag_peer_to_target": ll_p_to_t,
                "lead_lag_target_to_peer": ll_t_to_p,
                "net_lead_lag_peer_to_target": net_p_to_t,
                "lead_lag_n_overlap": min(n_ll1, n_ll2),
                "target_beta_to_proxy": beta_t,
                "peer_beta_to_proxy": beta_p,
            }

        # Trailing 20d median turnover value (TWD) — honest liquidity proxy
        t20 = turnovers_df[peer_id].dropna().tail(20)
        med_turnover_20 = float(t20.median()) if not t20.empty else 0.0
        if not math.isfinite(med_turnover_20) or med_turnover_20 < 0:
            med_turnover_20 = 0.0

        sc_info = sc_map.get(peer_id)
        source_kinds = ["statistical_correlation"]
        if p_sector == target_sector and target_sector != "unknown":
            source_kinds.append("official_classification")
        if sc_info is not None:
            source_kinds.append("documented_supply_chain")

        edges.append({
            "peer_id": peer_id,
            "peer_name": p_meta.get("stock_name", peer_id),
            "market": p_meta.get("market", "unknown"),
            "industry_category": p_sector,
            "thematic_group": p_theme,
            "same_official_industry": (p_sector == target_sector and target_sector != "unknown"),
            "same_thematic_group": (p_theme == target_theme),
            "documented_supply_chain": sc_info,
            "source_kinds": source_kinds,
            "trailing_20d_median_turnover_twd": round(med_turnover_20, 2),
            "windows": win_metrics,
        })

    # 4. Three Peer Weighting Schemes over `peers = universe \ {target}`
    equal_weights = {p: 1.0 / len(peers) for p in peers}

    turnovers_map = {e["peer_id"]: e["trailing_20d_median_turnover_twd"] for e in edges}
    tot_turn = sum(turnovers_map.values())
    if tot_turn > 0:
        liq_weights = {p: turnovers_map[p] / tot_turn for p in peers}
    else:
        liq_weights = dict(equal_weights)

    pk = f"{primary_w}d"
    dyn_logits: dict[str, float] = {}
    for e in edges:
        m = e["windows"][pk]
        rc = m["residual_corr"] if m["residual_corr"] is not None else 0.0
        nl = m["net_lead_lag_peer_to_target"] if m["net_lead_lag_peer_to_target"] is not None else 0.0
        conf = m["residual_confidence"]
        dyn_logits[e["peer_id"]] = conf * (max(0.0, rc) + 0.5 * max(0.0, nl))
    dyn_weights = _softmax(dyn_logits, temperature=0.35)

    # Sanity invariants: target excluded, sums == 1.0
    for name, wdict in (
        ("equal_weight", equal_weights),
        ("liquidity_value_weight", liq_weights),
        ("dynamic_stat_weight", dyn_weights),
    ):
        assert target_id not in wdict, f"{name} leaked target_id"
        assert abs(sum(wdict.values()) - 1.0) < 1e-9, f"{name} sum != 1.0"

    for e in edges:
        pid = e["peer_id"]
        e["weights"] = {
            "equal_weight": round(equal_weights[pid], 6),
            "liquidity_value_weight": round(liq_weights[pid], 6),
            "dynamic_stat_weight": round(dyn_weights[pid], 6),
        }

    # 5. Dynamic Leader Identification across all peers (window = primary_w)
    tail_p = returns_df.index[-primary_w:]
    all_nodes = [target_id] + peers
    outward_lead: dict[str, float] = {}
    for i_node in peers:
        leads = []
        r_i_lag = returns_df.loc[tail_p, i_node].shift(1)
        r_i_cur = returns_df.loc[tail_p, i_node]
        for j_node in all_nodes:
            if j_node == i_node:
                continue
            r_j_cur = returns_df.loc[tail_p, j_node]
            r_j_lag = returns_df.loc[tail_p, j_node].shift(1)
            l_out, _ = _safe_corr(r_i_lag, r_j_cur, min_overlap=max(5, min(10, primary_w // 3)))
            l_in, _ = _safe_corr(r_j_lag, r_i_cur, min_overlap=max(5, min(10, primary_w // 3)))
            if l_out is not None and l_in is not None:
                leads.append(l_out - l_in)
        outward_lead[i_node] = float(np.mean(leads)) if leads else 0.0

    # Combine standardized outward lead-lag + log-liquidity rank
    liq_vals = np.array([math.log1p(turnovers_map[p]) for p in peers], dtype=float)
    liq_min, liq_max = float(liq_vals.min()), float(liq_vals.max())
    liq_norm = {
        p: ((math.log1p(turnovers_map[p]) - liq_min) / (liq_max - liq_min) if liq_max > liq_min else 0.5)
        for p in peers
    }
    leader_ranking = []
    for p in peers:
        pm = metadata.get(p, {"stock_name": p})
        score = outward_lead[p] + 0.08 * liq_norm[p]
        leader_ranking.append({
            "stock_id": p,
            "stock_name": pm.get("stock_name", p),
            "mean_net_outward_lead_lag": round(outward_lead[p], 6),
            "liquidity_rank_norm": round(liq_norm[p], 4),
            "leader_score": round(score, 6),
        })
    leader_ranking.sort(key=lambda x: x["leader_score"], reverse=True)

    # 6. Sector Breadth & Relative Strength (STRICTLY excluding target!)
    def _breadth_for(peer_subset: list[str], label: str) -> dict[str, Any]:
        assert target_id not in peer_subset, "target leaked into sector breadth"
        if not peer_subset:
            return {"group_label": label, "n_peers": 0, "breadth_above_ma20": None, "peer_median_return_20d": None}
        above = 0
        valid_ma = 0
        rets_20 = []
        for pid in peer_subset:
            c = closes_df[pid].dropna()
            if len(c) >= 20:
                ma20 = float(c.tail(20).mean())
                valid_ma += 1
                if float(c.iloc[-1]) > ma20:
                    above += 1
            if len(c) >= 21:
                rets_20.append(float(math.log(c.iloc[-1] / c.iloc[-21])))
        return {
            "group_label": label,
            "n_peers": len(peer_subset),
            "n_valid_ma20": valid_ma,
            "breadth_above_ma20": round(above / valid_ma, 4) if valid_ma > 0 else None,
            "peer_median_return_20d": round(float(np.median(rets_20)), 6) if rets_20 else None,
        }

    tc = closes_df[target_id].dropna()
    target_ret_20 = round(float(math.log(tc.iloc[-1] / tc.iloc[-21])), 6) if len(tc) >= 21 else None
    same_ind_peers = [e["peer_id"] for e in edges if e["same_official_industry"]]
    same_theme_peers = [e["peer_id"] for e in edges if e["same_thematic_group"]]
    ind_breadth = _breadth_for(same_ind_peers, f"official_industry:{target_sector}")
    theme_breadth = _breadth_for(same_theme_peers, f"thematic_group:{target_theme}")
    univ_breadth = _breadth_for(peers, "all_peers_excl_target")

    def _rel_str(t_ret: float | None, p_ret: float | None) -> float | None:
        if t_ret is None or p_ret is None:
            return None
        return round(t_ret - p_ret, 6)

    ind_breadth["target_relative_strength_20d"] = _rel_str(target_ret_20, ind_breadth["peer_median_return_20d"])
    theme_breadth["target_relative_strength_20d"] = _rel_str(target_ret_20, theme_breadth["peer_median_return_20d"])
    univ_breadth["target_relative_strength_20d"] = _rel_str(target_ret_20, univ_breadth["peer_median_return_20d"])

    # 7. Sort convenient summary views
    edges_by_dyn = sorted(edges, key=lambda e: e["weights"]["dynamic_stat_weight"], reverse=True)
    edges_by_res = sorted(
        edges,
        key=lambda e: (e["windows"][pk]["residual_corr"] if e["windows"][pk]["residual_corr"] is not None else -9.0),
        reverse=True,
    )
    edges_by_lead = sorted(
        edges,
        key=lambda e: (e["windows"][pk]["net_lead_lag_peer_to_target"] if e["windows"][pk]["net_lead_lag_peer_to_target"] is not None else -9.0),
        reverse=True,
    )

    return {
        "schema_version": "mp-gated-stock-relation-v1",
        "cutoff_date": cutoff_str,
        "latest_available_date": str(returns_df.index[-1]),
        "target_id": target_id,
        "target_name": target_meta.get("stock_name", target_id),
        "target_industry": target_sector,
        "target_thematic_group": target_theme,
        "target_return_20d": target_ret_20,
        "proxy_id": proxy_id,
        "primary_window": primary_w,
        "windows": list(windows),
        "n_universe_excl_proxy": len(peers) + 1,
        "n_peers_excl_target": len(peers),
        "edges": edges_by_dyn,
        "top_residual_peers": [
            {
                "peer_id": e["peer_id"],
                "peer_name": e["peer_name"],
                "return_corr_60d": e["windows"][pk]["return_corr"],
                "residual_corr_60d": e["windows"][pk]["residual_corr"],
                "net_lead_lag_60d": e["windows"][pk]["net_lead_lag_peer_to_target"],
                "confidence": e["windows"][pk]["residual_confidence"],
                "dynamic_stat_weight": e["weights"]["dynamic_stat_weight"],
                "liquidity_value_weight": e["weights"]["liquidity_value_weight"],
                "equal_weight": e["weights"]["equal_weight"],
                "source_kinds": e["source_kinds"],
            }
            for e in edges_by_res[:10]
        ],
        "top_leading_peers_into_target": [
            {
                "peer_id": e["peer_id"],
                "peer_name": e["peer_name"],
                "lead_lag_peer_to_target": e["windows"][pk]["lead_lag_peer_to_target"],
                "lead_lag_target_to_peer": e["windows"][pk]["lead_lag_target_to_peer"],
                "net_lead_lag_peer_to_target": e["windows"][pk]["net_lead_lag_peer_to_target"],
                "n_overlap": e["windows"][pk]["lead_lag_n_overlap"],
            }
            for e in edges_by_lead[:8]
        ],
        "leader_ranking_top10": leader_ranking[:10],
        "sector_breadth": {
            "official_industry": ind_breadth,
            "thematic_group": theme_breadth,
            "universe_excl_target": univ_breadth,
        },
        "weights_summary": {
            "equal_weight_sum": round(sum(equal_weights.values()), 10),
            "liquidity_value_weight_sum": round(sum(liq_weights.values()), 10),
            "dynamic_stat_weight_sum": round(sum(dyn_weights.values()), 10),
            "liquidity_weight_note": "Proxy using trailing 20d median Trading_money (TWD); free FinMind lacks historical float market cap.",
        },
        "disclosure": {
            "market_proxy_note": "0050 ETF used as market-return proxy (not total-return TAIEX).",
            "gnn_trained": False,
            "dqn_retrained": False,
            "ri_001": "OPEN",
            "ri_002": "OPEN",
        },
    }


def render_relation_graph(
    report: dict[str, Any],
    bars_by_id: dict[str, pd.DataFrame],
    out_png: Path,
    top_k: int = 10,
) -> Path:
    """Render an interpretable CJK ego-network + rolling 20/60/120 correlation chart."""
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cutoff_str = report["cutoff_date"]
    target_id = report["target_id"]
    target_name = report["target_name"]
    pk = f"{report['primary_window']}d"

    top_edges = report["edges"][:top_k]

    fig, (ax_net, ax_roll) = plt.subplots(1, 2, figsize=(16, 7.2), gridspec_kw={"width_ratios": [1.15, 1.0]})
    fig.patch.set_facecolor("#F8FAFC")

    # ---- Left: Interpretable Ego-Network ----
    ax_net.set_facecolor("#FFFFFF")
    ax_net.set_xlim(-1.55, 1.55)
    ax_net.set_ylim(-1.48, 1.48)
    ax_net.set_aspect("equal")
    ax_net.axis("off")

    n = len(top_edges)
    angles = np.linspace(0, 2 * math.pi, n, endpoint=False)
    for idx, (e, ang) in enumerate(zip(top_edges, angles)):
        m = e["windows"][pk]
        rc = m["residual_corr"] if m["residual_corr"] is not None else 0.0
        nl = m["net_lead_lag_peer_to_target"] if m["net_lead_lag_peer_to_target"] is not None else 0.0
        dw = e["weights"]["dynamic_stat_weight"]
        # Closer radius = stronger residual correlation
        dist = 1.08 - 0.38 * max(0.0, min(1.0, rc))
        px, py = dist * math.cos(ang), dist * math.sin(ang)

        color = "#DC2626" if rc >= 0.35 else ("#EA580C" if rc >= 0.15 else ("#2563EB" if rc < 0 else "#64748B"))
        lw = 1.2 + 18.0 * dw
        ls = "-" if "documented_supply_chain" in e["source_kinds"] else "--"

        ax_net.plot([0, px], [0, py], color=color, linewidth=lw, linestyle=ls, alpha=0.72, zorder=1)
        if abs(nl) >= 0.08:
            # Draw directional arrow showing 1-session lead-lag
            start = (px * 0.72, py * 0.72) if nl > 0 else (px * 0.28, py * 0.28)
            end = (px * 0.28, py * 0.28) if nl > 0 else (px * 0.72, py * 0.72)
            arrow = FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=13, color="#0F172A", linewidth=1.2, zorder=3)
            ax_net.add_patch(arrow)

        # Node circle
        node_size = 1150 + 3200 * dw
        node_color = "#FEF3C7" if "documented_supply_chain" in e["source_kinds"] else "#E2E8F0"
        edge_col = "#B45309" if "documented_supply_chain" in e["source_kinds"] else "#475569"
        ax_net.scatter([px], [py], s=node_size, color=node_color, edgecolor=edge_col, linewidth=1.6, zorder=4)
        short_name = e["peer_name"] if len(e["peer_name"]) <= 4 else e["peer_name"][:4]
        ax_net.text(px, py + 0.005, f"{e['peer_id']}\n{short_name}", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#0F172A", zorder=5)
        ax_net.text(
            px, py - 0.19,
            f"resρ={rc:+.2f}  w={dw:.2%}\nlag={nl:+.2f}",
            ha="center", va="top", fontsize=7.5, color="#334155",
            bbox=dict(boxstyle="round,pad=0.18", facecolor="#FFFFFF", edgecolor="#CBD5E1", alpha=0.92),
            zorder=6,
        )

    # Target center node
    ax_net.scatter([0], [0], s=1900, color="#1D4ED8", edgecolor="#0F172A", linewidth=2.2, zorder=7)
    ax_net.text(0, 0, f"{target_id}\n{target_name}", ha="center", va="center", fontsize=11, fontweight="bold", color="#FFFFFF", zorder=8)

    ax_net.set_title(
        f"MP-Gated Stock 關係圖（Ego-Network，cutoff={cutoff_str}）\n"
        f"實線=文獻供應鏈邊｜虛線=統計邊｜線寬=動態權重｜箭頭=|net lead-lag|≥0.08",
        fontsize=11, fontweight="bold", color="#0F172A", pad=10,
    )

    # ---- Right: Rolling 20/60/120 Return Correlation Evolution ----
    ax_roll.set_facecolor("#FFFFFF")
    close_map = {}
    for sid in [target_id] + [e["peer_id"] for e in top_edges[:3]]:
        df = bars_by_id[sid]
        df = df.loc[df["date"] <= cutoff_str].sort_values("date").drop_duplicates(subset=["date"], keep="last")
        s = pd.Series(pd.to_numeric(df["close"], errors="coerce").to_numpy(dtype=float), index=pd.to_datetime(df["date"]))
        close_map[sid] = s
    cdf = pd.DataFrame(close_map).sort_index()
    rdf = np.log(cdf / cdf.shift(1))

    palette = ["#DC2626", "#2563EB", "#059669"]
    top_peer = top_edges[0]
    p0_id = top_peer["peer_id"]
    p0_name = top_peer["peer_name"]
    for w, ls, alpha in ((20, ":", 0.72), (60, "-", 0.95), (120, "--", 0.85)):
        series = rdf[target_id].rolling(w, min_periods=max(10, w // 2)).corr(rdf[p0_id])
        ax_roll.plot(series.index, series.values, label=f"{p0_id} {p0_name} ({w}d)", linestyle=ls, linewidth=2.0 if w == 60 else 1.5, color=palette[0], alpha=alpha)

    for idx, peer in enumerate(top_edges[1:3], start=1):
        pid, pname = peer["peer_id"], peer["peer_name"]
        series = rdf[target_id].rolling(60, min_periods=30).corr(rdf[pid])
        ax_roll.plot(series.index, series.values, label=f"{pid} {pname} (60d)", linestyle="-", linewidth=1.6, color=palette[idx], alpha=0.85)

    ax_roll.axhline(0.0, color="#64748B", linewidth=0.9, linestyle="-")
    ax_roll.set_ylim(-0.4, 1.0)
    ax_roll.grid(True, color="#E2E8F0", linewidth=0.7)
    ax_roll.set_title(f"{target_id} {target_name} 與前三大動態權重同業之滾動相關係數（嚴格因果 ≤ {cutoff_str}）", fontsize=10.5, fontweight="bold", color="#0F172A", pad=10)
    ax_roll.set_ylabel("Daily Log-Return Correlation")
    ax_roll.legend(loc="lower left", fontsize=8.5, frameon=True, facecolor="#FFFFFF")
    fig.autofmt_xdate()

    fig.suptitle(
        f"DuoAI MP-Gated Stock Phase 1｜{report['n_universe_excl_proxy']} 檔台股代表性樣本｜市場代理={report['proxy_id']}（未訓練 GNN/DQN）",
        fontsize=12.5, fontweight="bold", color="#0F172A", y=0.99,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(out_png, dpi=150)
    plt.close(fig)
    return out_png


def write_markdown_report(
    report: dict[str, Any],
    out_md: Path,
    png_path: Path | None = None,
    png_sha256: str | None = None,
) -> Path:
    lines = [
        f"# MP-Gated Stock Phase 1 關係引擎報告（{report['target_id']} {report['target_name']}）",
        "",
        f"- **截止日期（PIT Cutoff）**：`{report['cutoff_date']}`（資料最新日 `{report['latest_available_date']}`）",
        f"- **樣本池大小**：`{report['n_universe_excl_proxy']}` 檔代表性台股（排除標的後共 `{report['n_peers_excl_target']}` 檔 peers）",
        f"- **市場代理 ETF**：`{report['proxy_id']}`（用於 OLS 殘差化，非含息加權指數）",
        f"- **主觀察視窗**：`{report['primary_window']}d`（同步計算 `{report['windows']}`）",
        f"- **GNN/DQN 訓練狀態**：`gnn_trained={report['disclosure']['gnn_trained']}`、`dqn_retrained={report['disclosure']['dqn_retrained']}`",
        f"- **研究閘門**：`RI-001={report['disclosure']['ri_001']}`、`RI-002={report['disclosure']['ri_002']}`",
    ]
    if png_path and png_sha256:
        lines.append(f"- **關係圖 SHA-256**：`{png_sha256}`（`{png_path.name}`）")
    lines.extend([
        "",
        "## 1. 前 10 大動態統計殘差相關同業（排除標的自身）",
        "",
        "| Peer | 產業 / 主題 | 報酬相關 60d | 殘差相關 60d | 淨領先落後 60d | 信心度 | 動態權重 | 流動性代理權重 | 等權 | 邊來源 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for row in report["top_residual_peers"]:
        rc = f"{row['return_corr_60d']:+.3f}" if row["return_corr_60d"] is not None else "N/A"
        rrc = f"{row['residual_corr_60d']:+.3f}" if row["residual_corr_60d"] is not None else "N/A"
        nl = f"{row['net_lead_lag_60d']:+.3f}" if row["net_lead_lag_60d"] is not None else "N/A"
        kinds = ", ".join(row["source_kinds"])
        lines.append(
            f"| {row['peer_id']} {row['peer_name']} | - | {rc} | {rrc} | {nl} | {row['confidence']:.2f} | "
            f"{row['dynamic_stat_weight']:.2%} | {row['liquidity_value_weight']:.2%} | {row['equal_weight']:.2%} | `{kinds}` |"
        )
    lines.extend([
        "",
        "## 2. 動態領先指標排行（Top 8 Outward Lead-Lag + Liquidity）",
        "",
        "| 標的 | 平均淨領先 (peer→others) | 流動性分位 | 綜合領先分數 |",
        "|---|---:|---:|---:|",
    ])
    for r in report["leader_ranking_top10"][:8]:
        lines.append(f"| {r['stock_id']} {r['stock_name']} | {r['mean_net_outward_lead_lag']:+.4f} | {r['liquidity_rank_norm']:.2f} | {r['leader_score']:+.4f} |")

    sb = report["sector_breadth"]
    lines.extend([
        "",
        "## 3. 產業廣度與相對強度（嚴格排除標的自身）",
        "",
        f"- **官方產業群組（`{sb['official_industry']['group_label']}`）**：n={sb['official_industry']['n_peers']}、站上 MA20 比例={sb['official_industry']['breadth_above_ma20']}、相對強度 20d={sb['official_industry']['target_relative_strength_20d']}",
        f"- **主題群組（`{sb['thematic_group']['group_label']}`）**：n={sb['thematic_group']['n_peers']}、站上 MA20 比例={sb['thematic_group']['breadth_above_ma20']}、相對強度 20d={sb['thematic_group']['target_relative_strength_20d']}",
        f"- **全樣本池（排除標的）**：n={sb['universe_excl_target']['n_peers']}、站上 MA20 比例={sb['universe_excl_target']['breadth_above_ma20']}、相對強度 20d={sb['universe_excl_target']['target_relative_strength_20d']}",
        "",
        "## 4. 限制與揭露",
        "",
        f"- {report['weights_summary']['liquidity_weight_note']}",
        f"- {report['disclosure']['market_proxy_note']}",
        "- 本階段僅完成 Phase 0/1 關係引擎與視覺化，不構成任何投資建議或已驗證之交易優勢。",
    ])
    out_md = Path(out_md)
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_md
