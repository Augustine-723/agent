"""Quota-aware adaptive scheduling and truthful telemetry ledger for DuoAI autodev.

Pure deterministic decision engine (zero LLM calls). Reuses the existing
`orchestrator16.quota_status()` snapshot schema and integrates with
`autonomous_dev_loop.py` without introducing a parallel scheduler.

Safety & truthfulness invariants:
- Both applicable windows (short & weekly), finite percentages, fresh observation age,
  and non-elapsed reset timestamps are required before a provider is treated as eligible.
- Unknown, stale, or missing-window telemetry is NEVER treated as spendable headroom.
- Preserves emergency quota reserves, owner reserved capacity, and per-task cost margin.
- Never consumes quota merely to exhaust it; never fabricates tasks or reruns completed work.
- Tracks observed provider-wide deltas strictly PER WINDOW (never summing overlapping windows),
  labels pre-reset observations as `last_observed_before_reset` (never exact unused-at-reset),
  and counts `verified_outcomes` ONLY when `objective_verified` is explicitly True.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_RESERVE_SHORT_PCT = 15.0
DEFAULT_RESERVE_WEEKLY_PCT = 15.0
DEFAULT_OWNER_RESERVE_PCT = 15.0
DEFAULT_MAX_SNAPSHOT_AGE_S = 1800.0  # 30 minutes
DEFAULT_MIN_MARGIN_PCT = 2.0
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

_LEVEL_MAP = {
    "none": 0.0,
    "minimal": 1.0,
    "low": 2.0,
    "med": 5.0,
    "medium": 5.0,
    "high": 8.0,
    "critical": 10.0,
}

_PROVIDER_KEY_MAP = {
    "o": "codex",
    "g": "agy",
}


def _as_score(val: Any, default: float = 2.0) -> float:
    if val is None:
        return default
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val) if math.isfinite(float(val)) else default
    s = str(val).strip().lower()
    if s in _LEVEL_MAP:
        return _LEVEL_MAP[s]
    try:
        num = float(s)
        return num if math.isfinite(num) else default
    except ValueError:
        return default


def _to_epoch_s(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= 0:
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


def _estimate_task_cost_pct(obj: Optional[dict]) -> float:
    """Conservative estimated percentage-point headroom required to admit a task."""
    if not isinstance(obj, dict):
        return DEFAULT_MIN_MARGIN_PCT
    explicit = obj.get("estimated_cost_pct")
    if explicit is not None:
        val = _as_score(explicit, DEFAULT_MIN_MARGIN_PCT)
        return max(DEFAULT_MIN_MARGIN_PCT, val)
    raw_cost = obj.get("cost")
    if raw_cost is not None:
        return max(DEFAULT_MIN_MARGIN_PCT, _as_score(raw_cost, DEFAULT_MIN_MARGIN_PCT))
    return DEFAULT_MIN_MARGIN_PCT


def parse_quota_snapshot(
    raw_quota: Optional[dict],
    *,
    now_ts: Optional[float] = None,
    max_age_s: float = DEFAULT_MAX_SNAPSHOT_AGE_S,
) -> Dict[str, dict]:
    """Normalize and validate `orchestrator16.quota_status()` into per-provider windows.

    Strictly rejects:
      - missing short OR weekly window (both applicable windows required)
      - non-finite or non-percentage values
      - stale observations (age > max_age_s)
      - elapsed reset timestamps (reset_at_s <= now)
    """
    now = float(time.time() if now_ts is None else now_ts)
    out: Dict[str, dict] = {}
    if not isinstance(raw_quota, dict):
        return out
    snap = raw_quota.get("snapshot") if isinstance(raw_quota.get("snapshot"), dict) else raw_quota
    avail_map = raw_quota.get("available") if isinstance(raw_quota.get("available"), dict) else {}

    obs_ts = _to_epoch_s(raw_quota.get("at")) or _to_epoch_s(snap.get("at"))
    obs_age_s = (now - obs_ts) if obs_ts is not None else None
    is_stale = (obs_age_s is None) or (obs_age_s > float(max_age_s)) or (obs_age_s < -300.0)

    for raw_key, provider in _PROVIDER_KEY_MAP.items():
        block = snap.get(raw_key)
        if not isinstance(block, dict):
            continue
        rows = block.get("rows")
        if not isinstance(rows, list):
            continue
        short_w: Optional[dict] = None
        weekly_w: Optional[dict] = None
        reset_elapsed = False
        for r in rows:
            if not isinstance(r, dict):
                continue
            if provider == "agy" and not _is_primary_gemini_row(r):
                continue
            wkind = _classify_window(r)
            if wkind is None:
                continue
            unit = str(r.get("unit") or "").strip()
            if unit != "%":
                continue
            raw_left = r.get("left")
            if isinstance(raw_left, bool):
                continue
            try:
                left_val = float(raw_left)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(left_val) or not 0 <= left_val <= 100:
                continue
            left_pct = max(0.0, min(100.0, left_val))
            reset_s = _to_epoch_s(r.get("reset"))
            if reset_s is None:
                continue
            if reset_s <= now:
                reset_elapsed = True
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

        both_windows_present = (short_w is not None) and (weekly_w is not None)
        explicit_avail = avail_map.get(raw_key)
        exhausted = (
            (explicit_avail is False)
            or bool(short_w and short_w["exhausted"])
            or bool(weekly_w and weekly_w["exhausted"])
        )

        if not both_windows_present:
            status = "unknown_missing_window"
            known = False
        elif is_stale:
            status = "stale_observation"
            known = False
        elif reset_elapsed:
            status = "stale_reset_elapsed"
            known = False
        elif exhausted:
            status = "exhausted"
            known = True
        else:
            status = "ok"
            known = True

        out[provider] = {
            "provider": provider,
            "status": status,
            "known": known,
            "observed_at": obs_ts,
            "obs_age_s": round(obs_age_s, 1) if obs_age_s is not None else None,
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
    required_margin_pct: float = DEFAULT_MIN_MARGIN_PCT,
) -> dict:
    """Evaluate usable capacity, reserve protection, and eligibility for a provider."""
    extra_owner = float(owner_reserve_pct) if owner_active else 0.0
    eff_short_res = float(reserve_short_pct) + extra_owner
    eff_weekly_res = float(reserve_weekly_pct) + extra_owner
    status = str(provider_info.get("status") or "unknown")
    known = bool(provider_info.get("known"))

    short_w = provider_info.get("short")
    weekly_w = provider_info.get("weekly")

    usable_short = max(0.0, float(short_w["left_pct"]) - eff_short_res) if isinstance(short_w, dict) else None
    usable_weekly = max(0.0, float(weekly_w["left_pct"]) - eff_weekly_res) if isinstance(weekly_w, dict) else None

    if known and usable_short is not None and usable_weekly is not None:
        eff_usable = min(usable_short, usable_weekly)
    else:
        eff_usable = 0.0

    margin = max(0.0, float(required_margin_pct))
    if not known:
        eligible = False
        reason = status
    elif provider_info.get("exhausted"):
        eligible = False
        reason = "exhausted"
    elif eff_usable < margin:
        eligible = False
        reason = "insufficient_margin" if eff_usable > 0.0 else ("owner_reserved" if owner_active else "below_reserve")
    else:
        eligible = True
        reason = "eligible"

    weekly_surplus = bool(
        eligible
        and isinstance(weekly_w, dict)
        and weekly_w.get("hours_to_reset") is not None
        and weekly_w["hours_to_reset"] <= 24.0
        and usable_weekly is not None
        and usable_weekly >= 20.0
        and usable_short is not None
        and usable_short >= 10.0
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
        if short_w["exhausted"] or (usable_short is not None and usable_short < margin):
            reset_candidates.append(float(short_w["reset_at_s"]))
    if isinstance(weekly_w, dict) and weekly_w.get("reset_at_s"):
        if weekly_w["exhausted"] or (usable_weekly is not None and usable_weekly < margin):
            reset_candidates.append(float(weekly_w["reset_at_s"]))
    if reset_candidates:
        next_reset_s = min(reset_candidates)

    return {
        "provider": provider_info.get("provider"),
        "known": known,
        "status": status,
        "eligibility_reason": reason,
        "eligible": eligible,
        "exhausted": bool(provider_info.get("exhausted")),
        "observed_at": provider_info.get("observed_at"),
        "obs_age_s": provider_info.get("obs_age_s"),
        "short": short_w,
        "weekly": weekly_w,
        "usable_short_pct": round(usable_short, 3) if (known and usable_short is not None) else None,
        "usable_weekly_pct": round(usable_weekly, 3) if (known and usable_weekly is not None) else None,
        "effective_usable_pct": round(eff_usable, 3),
        "required_margin_pct": round(margin, 3),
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
    if obj.get("user_requested") is True:
        return 1
    text = f"{obj.get('id', '')} {obj.get('title', '')}".lower()
    if any(k in text for k in ("reliability", "fix", "blocker", "recovery", "fencing", "audit")):
        return 2
    if any(k in text for k in ("experiment", "ablation", "benchmark", "learning")):
        return 4
    return 3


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
    max_snapshot_age_s: float = DEFAULT_MAX_SNAPSHOT_AGE_S,
    base_interval_s: int = DEFAULT_BASE_INTERVAL_S,
    min_interval_s: int = DEFAULT_MIN_INTERVAL_S,
    max_interval_s: int = DEFAULT_MAX_INTERVAL_S,
    reserve_short_pct: float = DEFAULT_RESERVE_SHORT_PCT,
    reserve_weekly_pct: float = DEFAULT_RESERVE_WEEKLY_PCT,
    owner_reserve_pct: float = DEFAULT_OWNER_RESERVE_PCT,
    allow_replan_accel: bool = False,
    surplus_dormant_interval_s: int = 900,
) -> dict:
    """Compute a strict, fail-closed quota-aware scheduling decision (zero LLM calls)."""
    now = float(time.time() if now_ts is None else now_ts)
    ranked = rank_objectives(objectives)
    top_obj = ranked[0] if ranked else None
    req_margin = _estimate_task_cost_pct(top_obj)

    parsed = parse_quota_snapshot(raw_quota, now_ts=now, max_age_s=max_snapshot_age_s)
    assessed = {
        prov: assess_provider_capacity(
            info,
            reserve_short_pct=reserve_short_pct,
            reserve_weekly_pct=reserve_weekly_pct,
            owner_active=owner_active,
            owner_reserve_pct=owner_reserve_pct,
            required_margin_pct=req_margin,
        )
        for prov, info in parsed.items()
    }
    eligible = [a for a in assessed.values() if a["eligible"]]
    eligible.sort(key=lambda a: (a["pre_reset_surplus"], a["burn_urgency"], a["effective_usable_pct"]), reverse=True)
    eligible_names = [a["provider"] for a in eligible]
    any_known = any(a["known"] for a in assessed.values())

    if not host_ok:
        interval = max(int(base_interval_s), 900)
        return {
            "action": "defer_resource",
            "idle_reason": f"host_headroom_low:{host_reason}",
            "selected_objective_id": top_obj["id"] if top_obj else None,
            "selected_provider": None,
            "eligible_providers": [],
            "organization_hint": None,
            "recommended_interval_s": interval,
            "next_tick_at": round(now + interval, 2),
            "pre_reset_surplus": False,
            "owner_active": bool(owner_active),
            "quota_known": any_known,
            "providers": assessed,
        }

    if not ranked:
        has_surplus = any(a["pre_reset_surplus"] for a in eligible)
        if allow_replan_accel and has_surplus and not owner_active:
            interval = min(int(max_interval_s), max(int(min_interval_s), int(surplus_dormant_interval_s)))
            idle_reason = "no_pending_work_surplus_replan"
        else:
            interval = int(max_interval_s)
            idle_reason = "no_pending_work"
        return {
            "action": "dormant",
            "idle_reason": idle_reason,
            "selected_objective_id": None,
            "selected_provider": None,
            "eligible_providers": eligible_names,
            "organization_hint": None,
            "recommended_interval_s": interval,
            "next_tick_at": round(now + interval, 2),
            "pre_reset_surplus": has_surplus,
            "owner_active": bool(owner_active),
            "quota_known": any_known,
            "providers": assessed,
        }

    if not any_known:
        # Unknown, stale, or missing-window telemetry: fail CLOSED (zero LLM calls).
        statuses = sorted({a["status"] for a in assessed.values()}) if assessed else ["missing_snapshot"]
        return {
            "action": "defer_quota_unknown",
            "idle_reason": f"quota_unavailable:{','.join(statuses)}",
            "selected_objective_id": top_obj["id"],
            "selected_provider": None,
            "eligible_providers": [],
            "organization_hint": None,
            "recommended_interval_s": int(base_interval_s),
            "next_tick_at": round(now + int(base_interval_s), 2),
            "pre_reset_surplus": False,
            "owner_active": bool(owner_active),
            "quota_known": False,
            "providers": assessed,
        }

    if not eligible:
        resets = [a["next_reset_at_s"] for a in assessed.values() if a.get("next_reset_at_s") and a["next_reset_at_s"] > now]
        if resets:
            wait_s = max(int(min_interval_s), min(int(max_interval_s), int(min(resets) - now + 30)))
        else:
            wait_s = int(max_interval_s)
        idle_reason = "owner_reserved_capacity" if owner_active else "all_providers_exhausted_or_reserved"
        return {
            "action": "defer_owner" if owner_active else "defer_quota",
            "idle_reason": idle_reason,
            "selected_objective_id": top_obj["id"],
            "selected_provider": None,
            "eligible_providers": [],
            "organization_hint": None,
            "recommended_interval_s": wait_s,
            "next_tick_at": round(now + wait_s, 2),
            "pre_reset_surplus": False,
            "owner_active": bool(owner_active),
            "quota_known": True,
            "providers": assessed,
        }

    # Check if the top objective has a hard explicit provider preference
    preferred = str(top_obj.get("agent") or "").strip().lower()
    if preferred and top_obj.get("require_provider") is True:
        chosen = next((a for a in eligible if a["provider"] == preferred), None)
        if chosen is None:
            return {
                "action": "defer_quota",
                "idle_reason": f"required_provider_ineligible:{preferred}",
                "selected_objective_id": top_obj["id"],
                "selected_provider": None,
                "eligible_providers": eligible_names,
                "organization_hint": None,
                "recommended_interval_s": int(base_interval_s),
                "next_tick_at": round(now + int(base_interval_s), 2),
                "pre_reset_surplus": False,
                "owner_active": bool(owner_active),
                "quota_known": True,
                "providers": assessed,
            }
    elif preferred:
        chosen = next((a for a in eligible if a["provider"] == preferred), eligible[0])
    else:
        chosen = eligible[0]

    chosen_name = chosen["provider"]
    surplus = bool(chosen["pre_reset_surplus"])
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
        "eligible_providers": eligible_names,
        "organization_hint": org_hint,
        "recommended_interval_s": interval,
        "next_tick_at": round(now + interval, 2),
        "pre_reset_surplus": surplus,
        "owner_active": bool(owner_active),
        "quota_known": True,
        "providers": assessed,
    }


def _read_ledger(path: Path) -> dict:
    empty = {
        "providers": {},
        "last_observed_before_reset": [],
        "productive_seconds": 0.0,
        "idle_reasons": {},
        "idle_seconds_by_reason": {},
        "completed_sessions": 0,
        "verified_outcomes": 0,
        "total_sessions": 0,
        "last_decision": None,
        "updated_at": None,
    }
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return empty
        for k, v in empty.items():
            data.setdefault(k, v)
        return data
    except Exception:
        return empty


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
    objective_verified: bool = False,
    now_ts: Optional[float] = None,
) -> dict:
    """Persist truthful per-window provider observations, pre-reset records & verified outcomes.

    Never sums overlapping window percentages across short/weekly buckets.
    Never labels `last_observed_before_reset` as exact unused-at-reset.
    Increments `verified_outcomes` ONLY when `objective_verified` is explicitly True.
    """
    now = float(time.time() if now_ts is None else now_ts)
    ledger = _read_ledger(Path(ledger_path))
    prev_updated = ledger.get("updated_at")
    elapsed_since_last = max(0.0, now - float(prev_updated)) if isinstance(prev_updated, (int, float)) else 0.0
    prov_state = ledger.setdefault("providers", {})
    reset_log = ledger.setdefault("last_observed_before_reset", [])

    for prov, info in (decision.get("providers") or {}).items():
        if not info.get("known"):
            continue
        ps = prov_state.setdefault(prov, {"windows": {}})
        wins = ps.setdefault("windows", {})
        for wkind in ("short", "weekly"):
            curr = info.get(wkind)
            if not isinstance(curr, dict):
                continue
            prev = wins.get(wkind)
            curr_reset = curr.get("reset_at_s")
            curr_left = float(curr.get("left_pct") or 0.0)
            obs_delta = float(prev.get("observed_provider_delta_pct") or 0.0) if isinstance(prev, dict) else 0.0
            if isinstance(prev, dict):
                prev_reset = prev.get("reset_at_s")
                prev_left = float(prev.get("left_pct") or 0.0)
                if prev_reset is not None and curr_reset is not None and float(curr_reset) > float(prev_reset) + 60.0:
                    reset_log.append({
                        "provider": prov,
                        "window": wkind,
                        "previous_reset_at_s": prev_reset,
                        "last_observed_left_pct": round(prev_left, 3),
                        "last_observed_at": prev.get("at"),
                        "unused_at_reset_exact": None,  # unknown unless sampled at exact reset moment
                        "recorded_at": now,
                    })
                    if len(reset_log) > 200:
                        del reset_log[:-200]
                    obs_delta = 0.0
                elif curr_left < prev_left:
                    obs_delta = round(obs_delta + (prev_left - curr_left), 3)
            wins[wkind] = {
                "left_pct": curr_left,
                "reset_at_s": curr_reset,
                "observed_provider_delta_pct": obs_delta,
                "attribution": "provider_wide_not_autodev_only",
                "at": info.get("observed_at") or now,
            }

    idle_reason = str(decision.get("idle_reason") or "unknown")
    if decision.get("action") in ("dormant", "defer_quota", "defer_quota_unknown", "defer_resource", "defer_owner"):
        idle_map = ledger.setdefault("idle_reasons", {})
        idle_map[idle_reason] = int(idle_map.get(idle_reason, 0)) + 1
        idle_secs = ledger.setdefault("idle_seconds_by_reason", {})
        idle_secs[idle_reason] = round(float(idle_secs.get(idle_reason) or 0.0) + elapsed_since_last, 2)

    if session_duration_s > 0:
        ledger["productive_seconds"] = round(float(ledger.get("productive_seconds") or 0.0) + float(session_duration_s), 2)
    if outcome is not None:
        ledger["total_sessions"] = int(ledger.get("total_sessions") or 0) + 1
        if outcome in ("COMPLETED", "COMPLETED_PEER_AGREED"):
            ledger["completed_sessions"] = int(ledger.get("completed_sessions") or 0) + 1
        if objective_verified is True:
            ledger["verified_outcomes"] = int(ledger.get("verified_outcomes") or 0) + 1

    ledger["last_decision"] = {
        "action": decision.get("action"),
        "idle_reason": decision.get("idle_reason"),
        "selected_objective_id": decision.get("selected_objective_id"),
        "selected_provider": decision.get("selected_provider"),
        "eligible_providers": list(decision.get("eligible_providers") or []),
        "organization_hint": decision.get("organization_hint"),
        "recommended_interval_s": decision.get("recommended_interval_s"),
        "next_tick_at": decision.get("next_tick_at"),
        "pre_reset_surplus": bool(decision.get("pre_reset_surplus")),
        "owner_active": bool(decision.get("owner_active")),
    }
    ledger["updated_at"] = now
    _write_ledger(Path(ledger_path), ledger)
    return ledger


def should_run_now(
    ledger_path: Path,
    objectives: List[dict],
    *,
    paused: bool = False,
    now_ts: Optional[float] = None,
) -> Tuple[bool, str]:
    """Deterministic systemd wake gate (zero LLM calls).

    Allows a fast periodic timer (e.g. `*:0/3`) while honoring the scheduler's dynamic
    `next_tick_at` cooldown. Real tier-1 user tasks bypass cooldown immediately.
    """
    if paused:
        return False, "paused"
    ranked = rank_objectives(objectives)
    if ranked and _objective_tier(ranked[0]) == 1:
        return True, "tier1_user_task_immediate"
    now = float(time.time() if now_ts is None else now_ts)
    ledger = _read_ledger(Path(ledger_path))
    last_dec = ledger.get("last_decision")
    if not isinstance(last_dec, dict):
        return True, "no_prior_decision"
    next_at = last_dec.get("next_tick_at")
    if isinstance(next_at, (int, float)) and now < float(next_at):
        remaining_s = int(float(next_at) - now)
        return False, f"waiting_next_tick:{remaining_s}s"
    return True, "interval_elapsed"


def detect_owner_active(
    *,
    studio_db_path: Optional[Path] = None,
    cli_leases_dir: Optional[Path] = None,
    now_ts: Optional[float] = None,
    lease_max_age_s: float = 300.0,
    ignore_lease: Optional[str] = None,
) -> Tuple[bool, str]:
    """Read-only task check; probe real dispatch17 flock leases, not file mtime.

    dispatch17.owner is 'duo' even for user submissions, so all active runtime
    work is treated conservatively as owner workload. Unknown is protective.
    ignore_lease is solely for a lease already held by the current caller.
    """
    import sqlite3
    import fcntl
    from contextlib import closing
    db_p = Path(studio_db_path) if studio_db_path else Path.home() / ".duo-research" / "studio.sqlite"
    leases_p = Path(cli_leases_dir) if cli_leases_dir else Path.home() / ".duo-research" / "cli-leases"
    try:
        with closing(sqlite3.connect(db_p.resolve().as_uri() + "?mode=ro", uri=True, timeout=2.0)) as con:
            count = con.execute("SELECT COUNT(*) FROM dispatch17 WHERE state IN ('RUNNING','QUEUED','DISPATCHED')").fetchone()[0]
        if count:
            return True, f"dispatch17_active:{count}"
    except (sqlite3.Error, OSError):
        return True, "owner_unknown_database"
    try:
        for entry in leases_p.iterdir():
            if entry.name == ignore_lease:
                continue
            if entry.is_symlink() or not entry.is_file():
                return True, "owner_unknown_lease"
            try:
                with entry.open("rb") as lease:
                    try:
                        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return True, f"interactive_lease:{entry.name}"
            except OSError:
                return True, "owner_unknown_lease"
    except OSError:
        return True, "owner_unknown_leases"
    return False, "owner_idle"


def effective_max_replans_per_day(
    decision: Optional[dict],
    *,
    base_cap: int = 8,
    hard_ceiling: int = 16,
) -> int:
    """Bounded adaptive daily replan cap: expands only on verified pre-reset surplus."""
    base = max(1, int(base_cap))
    ceil = max(base, int(hard_ceiling))
    if not isinstance(decision, dict):
        return base
    if (
        decision.get("quota_known") is True
        and decision.get("pre_reset_surplus") is True
        and not decision.get("owner_active")
        and bool(decision.get("eligible_providers"))
    ):
        return ceil
    return base


def format_quota_summary(ledger_path: Path, *, zh: bool = True) -> str:
    """Format a truthful concise summary of `autodev_quota_ledger.json` for daily digests."""
    ledger = _read_ledger(Path(ledger_path))
    provs = ledger.get("providers") or {}
    parts = []
    for prov in sorted(provs.keys()):
        wins = (provs[prov] or {}).get("windows") or {}
        w_bits = []
        for wk in ("short", "weekly"):
            w = wins.get(wk)
            if not isinstance(w, dict):
                continue
            left = w.get("left_pct")
            delta = w.get("observed_provider_delta_pct")
            obs = w.get("at")
            age = max(0, int(time.time() - obs)) if isinstance(obs, (int, float)) else None
            age_txt = f"{age}s" if age is not None else "unknown"
            w_bits.append(f"{wk} 上次觀測 {left}% (Δ {delta}%, age {age_txt})" if zh else f"{wk} last observed {left}% (Δ {delta}%, age {age_txt})")
        if w_bits:
            parts.append(f"{prov}: {', '.join(w_bits)}")
    prod_s = round(float(ledger.get("productive_seconds") or 0.0), 1)
    comp_n = int(ledger.get("completed_sessions") or 0)
    ver_n = int(ledger.get("verified_outcomes") or 0)
    idle_map = ledger.get("idle_reasons") or {}
    idle_txt = ", ".join(f"{k}:{v}" for k, v in sorted(idle_map.items())) or ("無" if zh else "none")
    pre_resets = len(ledger.get("last_observed_before_reset") or [])
    if zh:
        lines = [
            f"- **配額觀測（provider 整體，非單一歸因）**：{' ｜ '.join(parts) if parts else '尚無觀測'}",
            f"- **累計執行時間（非本日限定）**：{prod_s}s｜完成回合：{comp_n}｜客觀驗證：{ver_n}｜重置前觀測紀錄：{pre_resets} 筆（重置瞬間未用額度標示未知）",
            f"- **閒置/暫緩原因分布**：{idle_txt}",
        ]
    else:
        lines = [
            f"- **Quota (provider-wide, not autodev-only)**: {' | '.join(parts) if parts else 'no observation'}",
            f"- **Cumulative execution time (not daily-only)**: {prod_s}s | completed: {comp_n} | verified: {ver_n} | pre-reset records: {pre_resets} (exact unused-at-reset unknown)",
            f"- **Idle/defer reasons**: {idle_txt}",
        ]
    return "\n".join(lines)

