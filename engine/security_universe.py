"""Dynamic official security master resolver for TWSE stocks, TPEx stocks, and ETFs.

Design invariants:
- Uses official FinMind TaiwanStockInfo (no hardcoded universe, no scraping).
- Resolves tickers, Chinese names, English names, and common aliases.
- Explicitly returns RESOLVED / AMBIGUOUS / NOT_FOUND — never silently guesses.
- Computes security-specific Taiwan statutory sell tax (0.30% stocks, 0.10% ETFs).
"""
from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

import requests

import financial_simulation as fs

_FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
_HEADERS = {"User-Agent": "DuoAI-EducationalResearch/1.0"}

# Lightweight common English / alias map (supplement to official FinMind master).
_ALIASES = {
    "tsmc": "2330",
    "mediatek": "2454",
    "mtk": "2454",
    "hon hai": "2317",
    "foxconn": "2317",
    "quanta": "2382",
    "auras": "3017",
    "auras technology": "3017",
    "delta": "2308",
    "delta electronics": "2308",
    "ase": "3711",
    "fubon": "2881",
    "cathay": "2882",
    "ctbc": "2891",
    "evergreen": "2603",
    "uni-president": "1216",
    "formosa plastics": "1301",
    "china steel": "2002",
    "e ink": "8069",
    "vis": "5347",
    "globalwafers": "6488",
}


class SecurityMaster:
    """Cached official security master table spanning TWSE, TPEx, and ETFs."""

    def __init__(self, cache_path: str | Path | None = None, *, ttl_s: float = 86400.0):
        self.cache_path = Path(cache_path) if cache_path else None
        self.ttl_s = ttl_s
        self._records: list[dict[str, str]] | None = None

    def load(self, *, http_get=requests.get, force: bool = False) -> list[dict[str, str]]:
        if self._records is not None and not force:
            return self._records
        if not force and self.cache_path and self.cache_path.is_file():
            age = time.time() - self.cache_path.stat().st_mtime
            if age < self.ttl_s:
                data = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    self._records = data
                    return self._records

        r = http_get(
            _FINMIND_URL,
            params={"dataset": "TaiwanStockInfo"},
            headers=_HEADERS,
            timeout=20.0,
        )
        if r.status_code != 200:
            raise RuntimeError(f"finmind_security_master_http_{r.status_code}")
        raw_rows = r.json().get("data") or []
        by_id: dict[str, dict[str, str]] = {}
        for row in raw_rows:
            sid = str(row.get("stock_id") or "").strip()
            sname = str(row.get("stock_name") or "").strip()
            stype = str(row.get("type") or "").strip().lower()
            cat = str(row.get("industry_category") or "").strip()
            if not sid or not sname or stype not in ("twse", "tpex"):
                continue
            if sid not in by_id:
                by_id[sid] = {
                    "stock_id": sid,
                    "stock_name": sname,
                    "market": stype,
                    "category": cat,
                    "is_etf": str(cat.upper() == "ETF" or (sid.startswith("00") and len(sid) >= 4)),
                }
            elif cat.upper() == "ETF":
                by_id[sid]["category"] = "ETF"
                by_id[sid]["is_etf"] = "True"
        records = sorted(by_id.values(), key=lambda x: x["stock_id"])
        self._records = records
        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        return records

    def resolve(self, query: str, *, http_get=requests.get) -> dict[str, Any]:
        """Resolve ticker, Chinese name, English alias, or partial name explicitly."""
        q = str(query or "").strip()
        if not q:
            return {"status": "NOT_FOUND", "query": q, "candidates": []}
        rows = self.load(http_get=http_get)
        by_id = {r["stock_id"]: r for r in rows}

        # 1. Exact ticker match
        if q.isdigit() and q in by_id:
            return {"status": "RESOLVED", "query": q, "security": _annotate(by_id[q])}

        # 2. Alias match (case-insensitive)
        alias_id = _ALIASES.get(q.lower())
        if alias_id and alias_id in by_id:
            return {"status": "RESOLVED", "query": q, "security": _annotate(by_id[alias_id]), "matched_via": "alias"}

        # 3. Exact Chinese name match
        exact_name = [r for r in rows if r["stock_name"] == q]
        if len(exact_name) == 1:
            return {"status": "RESOLVED", "query": q, "security": _annotate(exact_name[0]), "matched_via": "exact_name"}

        # 4. Partial substring match (explicitly return AMBIGUOUS when multiple!)
        q_low = q.casefold()
        partial = [r for r in rows if q_low in r["stock_name"].casefold() or q_low == r["stock_id"].casefold()]
        if len(partial) == 1:
            return {"status": "RESOLVED", "query": q, "security": _annotate(partial[0]), "matched_via": "partial_name"}
        if len(partial) > 1:
            return {
                "status": "AMBIGUOUS",
                "query": q,
                "candidate_count": len(partial),
                "candidates": [_annotate(c) for c in partial[:10]],
            }
        return {"status": "NOT_FOUND", "query": q, "candidates": []}


def _annotate(rec: dict[str, str]) -> dict[str, Any]:
    is_etf = str(rec.get("is_etf")) == "True"
    sell_tax = 0.0010 if is_etf else 0.0030
    return {
        "stock_id": rec["stock_id"],
        "stock_name": rec["stock_name"],
        "market": rec["market"],
        "category": rec["category"],
        "is_etf": is_etf,
        "statutory_sell_tax_rate": sell_tax,
    }


def security_cost_model(security_info: dict[str, Any], *, commission_discount: float = 1.0, slippage_bps: float = 10.0) -> fs.TWSECostModel:
    """Return statutory Taiwan transaction cost model (0.10% ETF vs 0.30% stock sell tax)."""
    is_etf = bool(security_info.get("is_etf", False))
    return fs.TWSECostModel(
        commission_rate=0.001425,
        commission_discount=commission_discount,
        sell_tax_rate=0.0010 if is_etf else 0.0030,
        slippage_bps=slippage_bps,
    )
