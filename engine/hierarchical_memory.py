"""M5 Research Prototype: Trusted Hierarchical Memory & Non-Destructive Legacy Recovery.

Isolated research module (NOT wired into production RC3 or live autodev scheduler).
Distinguishes:
  - objectively_verified: backed by trusted non-self-reported verifier evidence or owner confirmation
  - execution_completed_unverified: completed run (>=1.0s) without objective verification receipt
  - failure_warning: FAILED / BLOCKED_TOOL_ACCESS / TIMED_OUT / ERROR (surfaced ONLY as warnings)
  - uncertain_observation: <1.0s stubs, incomplete provenance, ambiguous records (quarantined)
  - superseded: invalidated history retained for audit, never injected

Never deletes or mutates legacy rows. Prevents self-reported verification spoofing.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time

TRUSTED_VERIFIERS = frozenset({
    "unittest",
    "pytest",
    "artifact_sha256_gate",
    "independent_codex_review",
    "owner_confirmed",
})

FAILURE_STATES = frozenset({
    "FAILED",
    "TIMED_OUT",
    "BLOCKED_TOOL_ACCESS",
    "BLOCKED",
    "ERROR",
})

_DUR_RE = re.compile(r"\bdur=([0-9]+(?:\.[0-9]+)?)s\b")
_SECRET_RE = re.compile(
    r"(?i)(?:sk-[a-z0-9]{12,}|ghp_[a-z0-9]{20,}|(?:token|secret|password|api[_-]?key)\s*[:=]\s*[^\s,;]+)"
)


def _redact(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED]", str(text or ""))


def _parse_json(raw: str | dict | None) -> dict:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _is_trusted_verification(prov: dict, state: str) -> tuple[bool, str]:
    # Genuine owner-confirmed user-visible recovery evidence
    if state == "OWNER_CONFIRMED_USER_VISIBLE_RECOVERY":
        if prov.get("confirmed_at") and prov.get("evidence") and prov.get("source"):
            return True, "owner_confirmed"
    verifier = str(prov.get("verifier_id") or "").strip()
    if verifier not in TRUSTED_VERIFIERS:
        return False, "untrusted_or_missing_verifier"
    # Reject self-reported flags without concrete verifier receipt
    if prov.get("self_reported") is True:
        return False, "rejected_self_reported"
    if verifier in ("unittest", "pytest") and prov.get("test_exit_code") == 0:
        return True, verifier
    if verifier == "artifact_sha256_gate" and isinstance(prov.get("artifact_sha256"), str) and len(prov["artifact_sha256"]) == 64:
        return True, verifier
    if verifier == "independent_codex_review" and prov.get("review_verdict") == "PASS" and prov.get("reviewer_session_id"):
        return True, verifier
    if verifier == "owner_confirmed" and prov.get("confirmed_at") and prov.get("evidence"):
        return True, verifier
    return False, "incomplete_verifier_evidence"


def classify_episode(row: dict, *, receipt_dir: str | None = None, now_ts: int | None = None, max_age_s: int = 14 * 86400) -> dict:
    """Classify an episodic_lessons row non-destructively into its canonical memory tier."""
    now = int(time.time() if now_ts is None else now_ts)
    state = str(row.get("outcome_state") or "UNKNOWN").strip()
    text = str(row.get("lesson_text") or "")
    prov = _parse_json(row.get("provenance_json") if "provenance_json" in row else row.get("provenance"))
    superseded = bool(row.get("superseded", False))
    created_at = int(row.get("created_at") or 0)

    if superseded:
        tier = "superseded"
        reason = str(row.get("superseded_reason") or "marked_superseded")
    elif state in FAILURE_STATES:
        tier = "failure_warning"
        reason = f"terminal_failure_state:{state}"
    else:
        ok, v_reason = _is_trusted_verification(prov, state)
        if ok:
            if created_at and created_at < now - max_age_s:
                tier = "superseded"
                reason = "stale_beyond_max_age"
            else:
                tier = "objectively_verified"
                reason = f"verified_by:{v_reason}"
        else:
            m = _DUR_RE.search(text)
            dur = float(m.group(1)) if m else None
            if state == "COMPLETED" and dur is not None and dur < 1.0:
                tier = "uncertain_observation"
                reason = f"instant_stub_dur={dur}s"
            elif state == "COMPLETED" and prov.get("objective_id"):
                tier = "execution_completed_unverified"
                reason = f"unverified_completion:{v_reason}"
            else:
                tier = "uncertain_observation"
                reason = f"insufficient_provenance:{v_reason}"

    has_disk_receipt = False
    obj_id = str(prov.get("objective_id") or "").strip()
    if receipt_dir and obj_id and "/" not in obj_id and ".." not in obj_id:
        has_disk_receipt = os.path.isfile(os.path.join(receipt_dir, f"{obj_id}.md"))

    return {
        "source_task_id": row.get("source_task_id"),
        "project_id": row.get("project_id"),
        "tier": tier,
        "reason": reason,
        "outcome_state": state,
        "lesson_text": _redact(text),
        "created_at": created_at,
        "reverification_candidate": bool(tier == "execution_completed_unverified" and has_disk_receipt),
    }


def triage_legacy_db(
    con: sqlite3.Connection,
    *,
    project_id: str | None = None,
    receipt_dir: str | None = None,
    now_ts: int | None = None,
) -> dict:
    """Read-only non-destructive triage of existing episodic_lessons rows."""
    sql = (
        "SELECT id, project_id, source_task_id, agent_id, execution_policy, outcome_state, "
        "reward, lesson_text, provenance_json, superseded, superseded_reason, created_at "
        "FROM episodic_lessons"
    )
    params: tuple = ()
    if project_id:
        sql += " WHERE project_id=?"
        params = (str(project_id),)
    sql += " ORDER BY id ASC"
    cols = [
        "id", "project_id", "source_task_id", "agent_id", "execution_policy", "outcome_state",
        "reward", "lesson_text", "provenance_json", "superseded", "superseded_reason", "created_at",
    ]
    counts: dict[str, int] = {}
    items: list[dict] = []
    reverify_count = 0
    for tup in con.execute(sql, params).fetchall():
        row = dict(zip(cols, tup))
        c = classify_episode(row, receipt_dir=receipt_dir, now_ts=now_ts)
        counts[c["tier"]] = counts.get(c["tier"], 0) + 1
        if c["reverification_candidate"]:
            reverify_count += 1
        items.append(c)
    return {
        "total": len(items),
        "counts_by_tier": counts,
        "reverification_candidates": reverify_count,
        "items": items,
    }


def build_hierarchical_planning_context(
    con: sqlite3.Connection,
    project_id: str,
    *,
    receipt_dir: str | None = None,
    now_ts: int | None = None,
    max_verified: int = 3,
    max_warnings: int = 2,
    max_chars: int = 750,
    max_age_s: int = 14 * 86400,
) -> tuple[str, dict]:
    """Build strictly labeled hierarchical memory context.

    - verified lessons -> ONLY objectively_verified (trusted verifier or owner confirmation)
    - failure warnings -> failure_warning, explicitly labeled as pitfalls (NEVER verified successes)
    - uncertain_observation / <1s stubs / execution_completed_unverified / superseded -> EXCLUDED
    """
    proj = str(project_id or "").strip()
    if not proj:
        raise ValueError("project_id is required for isolated hierarchical memory recall")
    triage = triage_legacy_db(con, project_id=proj, receipt_dir=receipt_dir, now_ts=now_ts)
    verified = [i for i in triage["items"] if i["tier"] == "objectively_verified"]
    warnings = [i for i in triage["items"] if i["tier"] == "failure_warning"]

    # Most recent first; deduplicate identical warning texts
    verified.sort(key=lambda x: x["created_at"], reverse=True)
    warnings.sort(key=lambda x: x["created_at"], reverse=True)
    dedup_warnings: list[dict] = []
    seen_w: set[str] = set()
    for w in warnings:
        key = re.sub(r"\bdur=[0-9.]+s", "", w["lesson_text"]).strip()
        if key in seen_w:
            continue
        seen_w.add(key)
        dedup_warnings.append(w)

    sections: list[str] = []
    used_verified = 0
    used_warnings = 0

    if verified:
        lines = ["Objectively verified lessons (trusted-verifier/owner-confirmed, project-scoped):"]
        for v in verified[:max_verified]:
            lt = v["lesson_text"]
            if len(lt) > 320:
                lt = lt[:317].rstrip() + "..."
            lines.append(f"- [{v['reason']}] {lt}")
            used_verified += 1
        sections.append("\n".join(lines))

    if dedup_warnings:
        lines = ["Known pitfalls / failure warnings (do NOT treat as successful patterns):"]
        for w in dedup_warnings[:max_warnings]:
            wt = w["lesson_text"]
            if len(wt) > 180:
                wt = wt[:177].rstrip() + "..."
            lines.append(f"- [warning:{w['outcome_state']}] {wt}")
            used_warnings += 1
        sections.append("\n".join(lines))

    text = "\n\n".join(sections)
    if len(text) > max_chars:
        text = text[: max_chars - 3].rstrip() + "..."
    meta = {
        "total_scanned": triage["total"],
        "counts_by_tier": triage["counts_by_tier"],
        "injected_verified": used_verified,
        "injected_warnings": used_warnings,
        "quarantined_stubs_or_uncertain": triage["counts_by_tier"].get("uncertain_observation", 0),
        "cold_start_verified_zero": used_verified == 0,
    }
    return text, meta
