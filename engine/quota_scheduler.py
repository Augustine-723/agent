"""Quota-aware adaptive scheduling and ledger for DuoAI autonomous development.

Pure deterministic decision engine (zero LLM calls). Reuses the existing
`orchestrator16.quota_status()` snapshot schema and integrates with
`autonomous_dev_loop.py` without introducing a parallel scheduler.

Safety & efficiency invariants:
- Preserves emergency quota reserves (short-term & weekly) and owner reserved capacity.
- Never consumes quota merely to exhaust it; accelerates only when valuable approved
  pending work exists and substantial usable quota remains close to reset.
- Ranks work strictly: (1) real user tasks, (2) verified product reliability,
  (3) autonomous intelligence research, (4) controlled experiments & continuous learning.
- Tracks actual consumption deltas, unused quota at reset, productive time, idle reasons,
  and objectively verified outcomes.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

DEFAULT_RESERVE_SHORT_PCT = 15.0
DEFAULT_RESERVE_WEEKLY_PCT = 15.0
DEFAULT_OWNER_RESERVE_PCT = 15.0
DEFAULT_BASE_INTERVAL_S = 900
DEFAULT_MIN_INTERVAL_S = 180
DEFAULT_MAX_INTERVAL_S = 3600

# Strict owner-approved priority tiers (lower number = higher priority)
PRIORITY_TIERS: Dict[str, int] = {
    "user_task": 1,
    "real_user_task": 1,
    "user": 1,
    "reliability": 2,
    "product_reliability": 2,
    "bugfix": 2,
    "security": 2,
    "research": 3,
    "intelligence_research": 3,
    "experiment": 4,
    "learning": 4,
    "continuous_learning": 4,
}

_PROVIDER_KEY_MAP = {
    "o": "codex",
    "g": "agy",
}

_PROVIDER_TO_KEY = {v: k for k, v in _PROVIDER_KEY_MAP.items()}


def _to_epoch_s(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if num <= 0:
        return None
    # orchestrator16 returns millisecond timestamps for resets
    return num / 1000.0 if num > 1e11 else num


def _classify_window(row: dict) -> Optional[str]:
    win = str(row.get("window") or "").lower().replace(" ", "")
    bucket = str(row.get("bucket") or "").lower()
    if "5h" in win or "5h" in bucket or "short" in win:
        return "short"
    if "168h" in win or "week" in win or "week" in bucket or "7d" in win:
        return "weekly"
    return None


def _is_primary_gemini_row(row: dict) -> bool:
    group = str(row.get("group") or "").lower()
    bucket = str(row.get("bucket") or "").lower()
    if not group and not bucket:
        return True
    return "gemini" in group or bucket.startswith("gemini-")


def parse_quota_snapshot(raw_quota: Optional[dict], *, now_ts: Optional[float] = None) -> Dict[str, dict]:
    """Normalize `orchestrator16.quota_status()` into per-provider short/weekly windows.

    Returns `{provider: {"short": {...}|None, "weekly": {...}|None, "exhausted": bool, "known": bool}}`.
    """
    now = float(time.time() if now_ts is None else now_ts)
    out: Dict[str, dict] = {}
    if not isinstance(raw_quota, dict):
        return out
    snap = raw_quota.get("snapshot") if isinstance(raw_quota.get("snapshot"), dict) else raw_quota
    avail_map = raw_quota.get("available") if isinstance(raw_quota.get("available"), dict) else {}

    for raw_key, provider in _PROVIDER_KEY_MAP.items():
        block = snap.get(raw_key)
        if not isinstance(block, dict):
            continue
        rows = block.get("rows")
        if not isinstance(rows, list):
            continue
        short_w: Optional[dict] = None
        weekly_w: Optional[dict] = None
        for r in rows:
            if not isinstance(r, dict):
                continue
            if provider == "agy" and not _is_primary_gemini_row(r):
                continue
            wkind = _classify_window(r)
            if wkind is None:
                continue
            try:
                left_pct = max(0.0, min(100.0, float(r.get("left"))))
            except (TypeError, ValueError):
                continue
            reset_s = _to_epoch_s(r.get("reset"))
            hours_to_reset = max(0.0, (reset_s - now) / 3600.0) if reset_s is not None else None
            info = {
                "left_pct": round(left_pct, 3),
                "reset_at_s": reset_s,
                "hours_to_reset": round(hours_to_reset, 3) if hours_to_reset is not None else None,
                "exhausted": bool(r.get("exhausted")) or left_pct <= 0.0,
            }
            if wkind == "short":
                short_w = info
            else:
                weekly_w = info
        if short_w is None and weekly_w is None:
            continue
        explicit_avail = avail_map.get(raw_key)
        exhausted = (
            (explicit_avail is False)
            or bool(short_w and short_w["exhausted"])
            or bool(weekly_w and weekly_w["exhausted"])
        )
        out[provider] = {
            "provider": provider,
            "known": True,
            "short": short_w,
            "weekly": weekly_w,
            "exhausted": exhausted,
        }
    return out


def assess_provider_capacity(
    provider_info: dict,
    *,
    reserve_short_pct: float = DEFAULT_RESERVE_SHORT_PCT,
    reserve_weekly_pct: float = DEFAULT_RESERVE_WEEKLY_PCT,
    owner_active: bool = False,
    owner_reserve_pct: float = DEFAULT_OWNER_RESERVE_PCT,
) -> dict:
    """Evaluate usable capacity, emergency reserve protection, and pre-reset surplus."""
    extra_owner = float(owner_reserve_pct) if owner_active else 0.0
    eff_short_res = float(reserve_short_pct) + extra_owner
    eff_weekly_res = float(reserve_weekly_pct) + extra_owner

    short_w = provider_info.get("short")
    weekly_w = provider_info.get("weekly")

    usable_short = max(0.0, float(short_w["left_pct"]) - eff_short_res) if isinstance(short_w, dict) else None
    usable_weekly = max(0.0, float(weekly_w["left_pct"]) - eff_weekly_res) if isinstance(weekly_w, dict) else None

    candidates = [u for u in (usable_short, usable_weekly) if u is not None]
    eff_usable = min(candidates) if candidates else 0.0
    eligible = (not provider_info.get("exhausted")) and (eff_usable > 0.0)

    # Pre-reset surplus: substantial USABLE quota would expire unused soon.
    weekly_surplus = bool(
        eligible
        and isinstance(weekly_w, dict)
        and weekly_w.get("hours_to_reset") is not None
        and weekly_w["hours_to_reset"] <= 24.0
        and usable_weekly is not None
        and usable_weekly >= 20.0
        and (usable_short is None or usable_short >= 10.0)
    )
    short_surplus = bool(
        eligible
        and isinstance(short_w, dict)
        and short_w.get("hours_to_reset") is not None
        and short_w["hours_to_reset"] <= 1.0
        and usable_short is not None
        and usable_short >= 25.0
    )
    pre_reset_surplus = weekly_surplus or short_surplus

    urgency_terms = [0.0]
    if eligible and isinstance(weekly_w, dict) and weekly_w.get("hours_to_reset") is not None and usable_weekly is not None:
        urgency_terms.append(min(1.0, (usable_weekly / 100.0) * (24.0 / max(weekly_w["hours_to_reset"], 1.0))))
    if eligible and isinstance(short_w, dict) and short_w.get("hours_to_reset") is not None and usable_short is not None:
        urgency_terms.append(min(1.0, (usable_short / 100.0) * (2.0 / max(short_w["hours_to_reset"], 0.25))))
    burn_urgency = round(max(urgency_terms), 4)

    next_reset_s = None
    reset_candidates = []
    if isinstance(short_w, dict) and short_w.get("reset_at_s"):
        if short_w["exhausted"] or (usable_short is not None and usable_short <= 0.0):
            reset_candidates.append(float(short_w["reset_at_s"]))
    if isinstance(weekly_w, dict) and weekly_w.get("reset_at_s"):
        if weekly_w["exhausted"] or (usable_weekly is not None and usable_weekly <= 0.0):
            reset_candidates.append(float(weekly_w["reset_at_s"]))
    if reset_candidates:
        next_reset_s = min(reset_candidates)

    return {
        "provider": provider_info.get("provider"),
        "eligible": eligible,
        "exhausted": bool(provider_info.get("exhausted")),
        "short": short_w,
        "weekly": weekly_w,
        "usable_short_pct": round(usable_short, 3) if usable_short is not None else None,
        "usable_weekly_pct": round(usable_weekly, 3) if usable_weekly is not None else None,
        "effective_usable_pct": round(eff_usable, 3),
        "pre_reset_surplus": pre_reset_surplus,
        "weekly_surplus": weekly_surplus,
        "short_surplus": short_surplus,
        "burn_urgency": burn_urgency,
        "next_reset_at_s": next_reset_s,
    }


def _objective_tier(obj: dict) -> int:
    raw = str(obj.get("category") or obj.get("priority_tier") or obj.get("kind") or "").strip().lower()
    if raw in PRIORITY_TIERS:
        return PRIORITY_TIERS[raw]
    # Infer conservatively from explicit tags/title only when category is omitted.
    if obj.get("user_requested") is True:
        return 1
    text = f"{obj.get('id', '')} {obj.get('title', '')}".lower()
    if any(k in text for k in ("reliability", "fix", "blocker", "recovery", "fencing", "audit")):
        return 2
    if any(k in text for k in ("experiment", "ablation", "benchmark", "learning")):
        return 4
    return 3


_LEVEL_MAP = {
    "none": 0.0,
    "minimal": 1.0,
    "low": 2.0,
    "med": 5.0,
    "medium": 5.0,
    "high": 8.0,
    "critical": 10.0,
}


def _as_score(val: Any, default: float = 2.0) -> float:
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().lower()
    if s in _LEVEL_MAP:
        return _LEVEL_MAP[s]
    try:
        return float(s)
    except ValueError:
        return default


def rank_objectives(objectives: List[dict]) -> List[dict]:
    """Return pending objectives ordered strictly by tier then (value - risk - cost)."""
    pending = [o for o in objectives if isinstance(o, dict) and o.get("status") == "pending"]

    def _sort_key(o: dict) -> Tuple[int, float, int, str]:
        tier = _objective_tier(o)
        value = _as_score(o.get("expected_value"), 5.0)
        risk = _as_score(o.get("risk"), 2.0)
        cost = _as_score(o.get("cost"), 2.0)
        score = value - 0.5 * risk - 0.3 * cost
        attempts = int(o.get("attempts", 0))
        return (tier, -score, attempts, str(o.get("id") or ""))

    return sorted(pending, key=_sort_key)


def _select_org_hint(obj: dict, eligible_providers: List[dict], *, pre_reset_surplus: bool) -> str:
    explicit = str(obj.get("org_mode") or "").strip().lower()
    if explicit in ("single", "peer_review", "swarm"):
        return explicit
    risk = _as_score(obj.get("risk"), 2.0)
    uncertainty = _as_score(obj.get("uncertainty"), 2.0)
    value = _as_score(obj.get("expected_value"), 5.0)
    n_prov = len(eligible_providers)
    tier = _objective_tier(obj)
    if n_prov >= 2 and pre_reset_surplus and tier in (2, 3) and (value >= 7.0 or uncertainty >= 6.0):
        return "swarm"
    if n_prov >= 2 and (risk >= 5.0 or uncertainty >= 5.0 or tier == 2 and value >= 6.0):
        return "peer_review"
    return "single"


def recommend_schedule(
    raw_quota: Optional[dict],
    objectives: List[dict],
    *,
    now_ts: Optional[float] = None,
    host_ok: bool = True,
    host_reason: str = "ok",
    owner_active: bool = False,
    base_interval_s: int = DEFAULT_BASE_INTERVAL_S,
    min_interval_s: int = DEFAULT_MIN_INTERVAL_S,
    max_interval_s: int = DEFAULT_MAX_INTERVAL_S,
    reserve_short_pct: float = DEFAULT_RESERVE_SHORT_PCT,
    reserve_weekly_pct: float = DEFAULT_RESERVE_WEEKLY_PCT,
    owner_reserve_pct: float = DEFAULT_OWNER_RESERVE_PCT,
) -> dict:
    """Compute a deterministic, quota-aware scheduling decision (zero LLM calls)."""
    now = float(time.time() if now_ts is None else now_ts)
    parsed = parse_quota_snapshot(raw_quota, now_ts=now)
    assessed = {
        prov: assess_provider_capacity(
            info,
            reserve_short_pct=reserve_short_pct,
            reserve_weekly_pct=reserve_weekly_pct,
            owner_active=owner_active,
            owner_reserve_pct=owner_reserve_pct,
        )
        for prov, info in parsed.items()
    }
    eligible = [a for a in assessed.values() if a["eligible"]]
    eligible.sort(key=lambda a: (a["pre_reset_surplus"], a["burn_urgency"], a["effective_usable_pct"]), reverse=True)

    ranked = rank_objectives(objectives)
    quota_known = bool(assessed)

    if not host_ok:
        interval = max(int(base_interval_s), 900)
        return {
            "action": "defer_resource",
            "idle_reason": f"host_headroom_low:{host_reason}",
            "selected_objective_id": ranked[0]["id"] if ranked else None,
            "selected_provider": None,
            "organization_hint": None,
            "recommended_interval_s": interval,
            "next_tick_at": round(now + interval, 2),
            "pre_reset_surplus": False,
            "owner_active": bool(owner_active),
            "quota_known": quota_known,
            "providers": assessed,
        }

    if not ranked:
        # Zero LLM waste when there is no approved pending work — NEVER consume quota just to exhaust it.
        interval = int(max_interval_s)
        return {
            "action": "dormant",
            "idle_reason": "no_pending_work",
            "selected_objective_id": None,
            "selected_provider": None,
            "organization_hint": None,
            "recommended_interval_s": interval,
            "next_tick_at": round(now + interval, 2),
            "pre_reset_surplus": any(a["pre_reset_surplus"] for a in eligible),
            "owner_active": bool(owner_active),
            "quota_known": quota_known,
            "providers": assessed,
        }

    if quota_known and not eligible:
        resets = [a["next_reset_at_s"] for a in assessed.values() if a.get("next_reset_at_s")]
        if resets:
            wait_s = max(int(min_interval_s), min(int(max_interval_s), int(min(resets) - now + 30)))
        else:
            wait_s = int(max_interval_s)
        idle_reason = "owner_reserved_capacity" if owner_active else "all_providers_exhausted_or_reserved"
        return {
            "action": "defer_owner" if owner_active else "defer_quota",
            "idle_reason": idle_reason,
            "selected_objective_id": ranked[0]["id"],
            "selected_provider": None,
            "organization_hint": None,
            "recommended_interval_s": wait_s,
            "next_tick_at": round(now + wait_s, 2),
            "pre_reset_surplus": False,
            "owner_active": bool(owner_active),
            "quota_known": quota_known,
            "providers": assessed,
        }

    top_obj = ranked[0]
    preferred = str(top_obj.get("agent") or "").strip().lower()
    chosen = None
    if eligible:
        if preferred:
            chosen = next((a for a in eligible if a["provider"] == preferred), None)
        if chosen is None:
            chosen = eligible[0]
        chosen_name = chosen["provider"]
        surplus = bool(chosen["pre_reset_surplus"])
    else:
        # Quota snapshot unavailable: fail safe to normal conservative pacing without blocking.
        chosen_name = preferred or "agy"
        surplus = False

    org_hint = _select_org_hint(top_obj, eligible, pre_reset_surplus=surplus)
    top_tier = _objective_tier(top_obj)

    if top_tier == 1:
        action = "run"
        interval = int(min_interval_s)
    elif surplus and not owner_active:
        action = "accelerate"
        interval = max(int(min_interval_s), min(300, int(base_interval_s)))
    elif owner_active:
        action = "run"
        interval = min(int(max_interval_s), max(int(base_interval_s), 1200))
    else:
        action = "run"
        interval = int(base_interval_s)

    return {
        "action": action,
        "idle_reason": "ok",
        "selected_objective_id": top_obj["id"],
        "selected_provider": chosen_name,
        "organization_hint": org_hint,
        "recommended_interval_s": interval,
        "next_tick_at": round(now + interval, 2),
        "pre_reset_surplus": surplus,
        "owner_active": bool(owner_active),
        "quota_known": quota_known,
        "providers": assessed,
    }


def _read_ledger(path: Path) -> dict:
    if not path.is_file():
        return {
            "providers": {},
            "unused_at_reset": [],
            "productive_seconds": 0.0,
            "idle_reasons": {},
            "verified_outcomes": 0,
            "total_sessions": 0,
            "last_decision": None,
            "updated_at": None,
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else _read_ledger(Path("/nonexistent"))
    except Exception:
        return _read_ledger(Path("/nonexistent"))


def _write_ledger(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, indent=2, ensure_ascii=False))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def update_ledger(
    ledger_path: Path,
    decision: dict,
    *,
    session_duration_s: float = 0.0,
    outcome: Optional[str] = None,
    now_ts: Optional[float] = None,
) -> dict:
    """Persist quota consumption deltas, unused-at-reset records, productive time & idle reasons."""
    now = float(time.time() if now_ts is None else now_ts)
    ledger = _read_ledger(Path(ledger_path))
    prov_state = ledger.setdefault("providers", {})
    unused_log = ledger.setdefault("unused_at_reset", [])

    for prov, info in (decision.get("providers") or {}).items():
        ps = prov_state.setdefault(prov, {"windows": {}, "consumed_pct_total": 0.0})
        wins = ps.setdefault("windows", {})
        for wkind in ("short", "weekly"):
            curr = info.get(wkind)
            if not isinstance(curr, dict):
                continue
            prev = wins.get(wkind)
            curr_reset = curr.get("reset_at_s")
            curr_left = float(curr.get("left_pct") or 0.0)
            if isinstance(prev, dict):
                prev_reset = prev.get("reset_at_s")
                prev_left = float(prev.get("left_pct") or 0.0)
                if prev_reset is not None and curr_reset is not None and float(curr_reset) > float(prev_reset) + 60.0:
                    unused_log.append({
                        "provider": prov,
                        "window": wkind,
                        "previous_reset_at_s": prev_reset,
                        "unused_pct": round(prev_left, 3),
                        "recorded_at": now,
                    })
                    # Keep bounded history
                    if len(unused_log) > 200:
                        del unused_log[:-200]
                elif curr_left < prev_left:
                    delta = prev_left - curr_left
                    ps["consumed_pct_total"] = round(float(ps.get("consumed_pct_total") or 0.0) + delta, 3)
            wins[wkind] = {"left_pct": curr_left, "reset_at_s": curr_reset, "at": now}

    idle_reason = str(decision.get("idle_reason") or "unknown")
    if decision.get("action") in ("dormant", "defer_quota", "defer_resource", "defer_owner"):
        idle_map = ledger.setdefault("idle_reasons", {})
        idle_map[idle_reason] = int(idle_map.get(idle_reason, 0)) + 1

    if session_duration_s > 0:
        ledger["productive_seconds"] = round(float(ledger.get("productive_seconds") or 0.0) + float(session_duration_s), 2)
    if outcome is not None:
        ledger["total_sessions"] = int(ledger.get("total_sessions") or 0) + 1
        if outcome in ("COMPLETED", "COMPLETED_PEER_AGREED"):
            ledger["verified_outcomes"] = int(ledger.get("verified_outcomes") or 0) + 1

    ledger["last_decision"] = {
        "action": decision.get("action"),
        "idle_reason": decision.get("idle_reason"),
        "selected_objective_id": decision.get("selected_objective_id"),
        "selected_provider": decision.get("selected_provider"),
        "organization_hint": decision.get("organization_hint"),
        "recommended_interval_s": decision.get("recommended_interval_s"),
        "next_tick_at": decision.get("next_tick_at"),
        "pre_reset_surplus": bool(decision.get("pre_reset_surplus")),
        "owner_active": bool(decision.get("owner_active")),
    }
    ledger["updated_at"] = now
    _write_ledger(Path(ledger_path), ledger)
    return ledger
