"""General-purpose goal achievement evaluation for autonomous execution.

Key design invariants:
- Never relies on exit codes, filenames, report length, or domain-specific keyword
  rules as completion criteria.
- Derives falsifiable acceptance criteria directly from the original objective.
- Evaluates actual artifacts, concrete evidence, completeness, and unresolved
  requirements.
- Strictly distinguishes four achievement stages:
    PLANNING -> PARTIAL_PROGRESS -> COMPLETED_DELIVERABLE -> VERIFIED_OUTCOME
- Enforces deterministic Python-side stage invariants (unmet criteria or
  unresolved requirements can never be promoted to COMPLETED_DELIVERABLE or
  VERIFIED_OUTCOME).
- Uses independent model review when uncertainty/complexity warrants its cost,
  and prevents infinite loops through adaptive resource and progress limits.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import time

STAGES = (
    "PLANNING",
    "PARTIAL_PROGRESS",
    "COMPLETED_DELIVERABLE",
    "INDEPENDENTLY_REVIEWED",
    "VERIFIED_OUTCOME",
)

NEXT_ACTIONS = (
    "accept",
    "continue",
    "replan",
    "delegate",
    "recover",
    "escalate_blocked",
)

_STAGE_RANK = {s: i for i, s in enumerate(STAGES)}


def _extract_json_obj(text: str):
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S).strip()
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _sha256_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _extract_referenced_artifacts(text: str, *, max_files: int = 8) -> list[dict]:
    """Inspect real local file paths referenced in the output without trusting existence as completion."""
    raw_paths = re.findall(r"file://(/[^\s)\]`\"'>]+)|(?<![A-Za-z0-9_])(/[A-Za-z0-9._/\-]+\.[A-Za-z0-9]{1,10})", str(text or ""))
    seen: set[str] = set()
    artifacts: list[dict] = []
    for g1, g2 in raw_paths:
        cand = (g1 or g2).rstrip(".,:;)")
        if cand in seen or len(cand) < 4:
            continue
        seen.add(cand)
        p = Path(cand)
        if p.is_file():
            try:
                sz = p.stat().st_size
                artifacts.append({
                    "path": str(p),
                    "exists": True,
                    "size_bytes": sz,
                    "sha256": _sha256_file(p) if sz <= 10 * 1024 * 1024 else None,
                })
            except OSError:
                pass
        if len(artifacts) >= max_files:
            break
    return artifacts


def derive_criteria(
    objective: dict,
    *,
    eval_runner=None,
    evaluator_provider: str | None = None,
    repo_root: Path | None = None,
    timeout_s: int = 60,
) -> list[dict]:
    """Derive falsifiable, domain-agnostic acceptance criteria from the original objective.

    Priority:
    1. Explicit `acceptance_criteria` list configured on the objective.
    2. Model-derived criteria via `eval_runner` when available.
    3. Minimal structural criterion requiring concrete fulfillment + verifiable evidence
       (zero domain-specific keyword heuristics).
    """
    explicit = objective.get("acceptance_criteria")
    if isinstance(explicit, list) and explicit:
        out = []
        for idx, item in enumerate(explicit, 1):
            if isinstance(item, str) and item.strip():
                out.append({
                    "id": f"c{idx}",
                    "description": item.strip(),
                    "verification_type": "evidence",
                    "required": True,
                })
            elif isinstance(item, dict) and str(item.get("description") or "").strip():
                out.append({
                    "id": str(item.get("id") or f"c{idx}"),
                    "description": str(item["description"]).strip(),
                    "verification_type": str(item.get("verification_type") or "evidence"),
                    "required": bool(item.get("required", True)),
                })
        if out:
            return out

    prompt_text = str(objective.get("prompt") or "").strip()
    if eval_runner is not None and evaluator_provider and prompt_text:
        derive_prompt = (
            "Derive 2 to 5 concise, falsifiable, domain-agnostic acceptance criteria "
            "for the following objective. Do NOT rely on exit codes, filenames, or report length. "
            "Each criterion must describe a concrete deliverable, evidence requirement, or verified outcome.\n\n"
            f"Objective:\n{prompt_text[:2000]}\n\n"
            'Return ONLY valid JSON: {"criteria": [{"id": "c1", "description": "...", '
            '"verification_type": "deliverable|evidence|deterministic|verification", "required": true}]}'
        )
        try:
            rc, out, _err = eval_runner(evaluator_provider, derive_prompt, repo_root, timeout_s)
            if rc == 0 and out:
                parsed = _extract_json_obj(out)
                raw_list = parsed.get("criteria") if isinstance(parsed, dict) else None
                if isinstance(raw_list, list) and raw_list:
                    derived = []
                    for idx, item in enumerate(raw_list[:6], 1):
                        if isinstance(item, dict) and str(item.get("description") or "").strip():
                            derived.append({
                                "id": str(item.get("id") or f"c{idx}"),
                                "description": str(item["description"]).strip()[:300],
                                "verification_type": str(item.get("verification_type") or "evidence"),
                                "required": bool(item.get("required", True)),
                            })
                    if derived:
                        return derived
        except Exception:
            pass

    return [
        {
            "id": "c1",
            "description": "The objective's actual requested deliverable is produced directly (not merely a plan or intent to execute later).",
            "verification_type": "deliverable",
            "required": True,
        },
        {
            "id": "c2",
            "description": "Claims and conclusions are supported by concrete, inspectable evidence or objectively verified results.",
            "verification_type": "evidence",
            "required": True,
        },
    ]


def should_invoke_independent_review(
    objective: dict,
    *,
    deterministic_verified: bool | None,
    has_artifacts: bool,
    uncertainty: str = "medium",
) -> tuple[bool, str]:
    """Cost-aware gate deciding whether independent model review is justified."""
    if objective.get("skip_goal_review") is True:
        return False, "explicitly_skipped"
    if deterministic_verified is True and int(objective.get("complexity", 2)) <= 2:
        return False, "deterministic_verification_sufficient"
    if objective.get("requires_objective_verification") or objective.get("requires_objective_receipt"):
        return True, "objective_verification_required"
    if int(objective.get("complexity", 2)) >= 3 or str(objective.get("risk", "low")) in ("medium", "high"):
        return True, "complexity_or_risk_justifies_review"
    if uncertainty in ("medium", "high"):
        return True, "uncertainty_justifies_review"
    if not has_artifacts and deterministic_verified is not True:
        return True, "no_deterministic_evidence"
    return False, "low_cost_skip"


def _normalize_eval_json(parsed: dict, criteria: list[dict]) -> dict | None:
    if not isinstance(parsed, dict):
        return None
    stage = str(parsed.get("stage") or "").strip().upper()
    if stage not in STAGES:
        return None
    raw_cr = parsed.get("criteria_results")
    if not isinstance(raw_cr, list):
        return None
    cr_out = []
    for item in raw_cr:
        if not isinstance(item, dict):
            continue
        met = item.get("met")
        if type(met) is not bool:
            return None
        cr_out.append({
            "id": str(item.get("id") or ""),
            "met": met,
            "evidence": str(item.get("evidence") or "").strip()[:300],
            "gap": str(item.get("gap") or "").strip()[:300],
        })
    if not cr_out:
        return None
    unresolved = [
        str(x).strip()[:240]
        for x in (parsed.get("unresolved_requirements") or [])
        if str(x).strip()
    ]
    conf = parsed.get("confidence", 0.5)
    try:
        conf = max(0.0, min(1.0, float(conf)))
    except (TypeError, ValueError):
        conf = 0.0
    rec = str(parsed.get("recommended_action") or "").strip().lower()
    if rec not in NEXT_ACTIONS:
        rec = "continue" if stage in ("PLANNING", "PARTIAL_PROGRESS") else "accept"
    return {
        "stage": stage,
        "criteria_results": cr_out,
        "unresolved_requirements": unresolved,
        "confidence": round(conf, 3),
        "recommended_action": rec,
        "action_rationale": str(parsed.get("action_rationale") or "").strip()[:300],
    }


def _enforce_stage_invariants(
    stage: str,
    criteria: list[dict],
    criteria_results: list[dict],
    unresolved: list[str],
    *,
    deterministic_verified: bool | None,
    independent_reviewer: bool,
    confidence: float,
) -> tuple[str, list[str]]:
    """Deterministically prevent false-completion regardless of what a model claims."""
    notes: list[str] = []
    req_ids = {c["id"] for c in criteria if c.get("required", True)}
    by_id = {cr["id"]: cr for cr in criteria_results if cr.get("id")}

    missing_req = [cid for cid in req_ids if cid not in by_id]
    unmet_req = [cid for cid in req_ids if cid in by_id and by_id[cid]["met"] is not True]
    met_count = sum(1 for cr in criteria_results if cr.get("met") is True)

    if deterministic_verified is False and stage in ("COMPLETED_DELIVERABLE", "VERIFIED_OUTCOME"):
        stage = "PARTIAL_PROGRESS" if met_count > 0 else "PLANNING"
        notes.append("downgraded_due_to_failed_deterministic_verification")

    if (missing_req or unmet_req or unresolved) and stage in ("COMPLETED_DELIVERABLE", "VERIFIED_OUTCOME"):
        stage = "PARTIAL_PROGRESS" if met_count > 0 else "PLANNING"
        notes.append("downgraded_unmet_or_unresolved_requirements")

    if stage == "VERIFIED_OUTCOME" and deterministic_verified is not True:
        # Model confidence and cross-provider agreement MUST NOT substitute for objective evidence.
        if independent_reviewer and confidence >= 0.75:
            stage = "INDEPENDENTLY_REVIEWED"
            notes.append("downgraded_reviewed_not_objectively_verified")
        else:
            stage = "COMPLETED_DELIVERABLE"
            notes.append("downgraded_lacks_objective_verification")
    elif stage == "INDEPENDENTLY_REVIEWED" and not independent_reviewer:
        stage = "COMPLETED_DELIVERABLE"
        notes.append("downgraded_same_provider_not_independent")

    return stage, notes


def evaluate_goal(
    objective: dict,
    output_text: str,
    *,
    exit_code: int | None = None,
    stderr_text: str = "",
    verification_exit_code: int | None = None,
    verification_output: str = "",
    criteria: list[dict] | None = None,
    eval_runner=None,
    evaluator_provider: str | None = None,
    executor_provider: str | None = None,
    repo_root: Path | None = None,
    timeout_s: int = 90,
) -> dict:
    """Evaluate actual goal achievement from objective criteria, artifacts, and evidence.

    NEVER treats exit_code==0, output length, or filenames as proof of completion.
    """
    out = str(output_text or "").strip()
    artifacts = _extract_referenced_artifacts(out)
    det_verified: bool | None = None
    if verification_exit_code is not None:
        det_verified = (verification_exit_code == 0)

    eff_criteria = criteria if criteria is not None else derive_criteria(
        objective,
        eval_runner=eval_runner if objective.get("derive_criteria_with_model") else None,
        evaluator_provider=evaluator_provider,
        repo_root=repo_root,
        timeout_s=min(60, timeout_s),
    )

    # Hard failure / empty deliverable: never claim completion.
    if exit_code is not None and exit_code != 0 and not out:
        return {
            "stage": "PLANNING",
            "goal_met": False,
            "verified": False,
            "criteria": eff_criteria,
            "criteria_results": [{"id": c["id"], "met": False, "evidence": "", "gap": f"process_failed_rc_{exit_code}"} for c in eff_criteria],
            "unresolved_requirements": [c["description"] for c in eff_criteria if c.get("required", True)],
            "artifacts": artifacts,
            "confidence": 1.0,
            "recommended_action": "recover",
            "action_rationale": f"Execution exited {exit_code} with no deliverable output.",
            "independent_review_used": False,
            "invariant_notes": ["empty_failed_output"],
            "deterministic_verified": det_verified,
        }

    if not out and not artifacts:
        return {
            "stage": "PLANNING",
            "goal_met": False,
            "verified": False,
            "criteria": eff_criteria,
            "criteria_results": [{"id": c["id"], "met": False, "evidence": "", "gap": "no_output_or_artifact"} for c in eff_criteria],
            "unresolved_requirements": [c["description"] for c in eff_criteria if c.get("required", True)],
            "artifacts": artifacts,
            "confidence": 1.0,
            "recommended_action": "continue",
            "action_rationale": "No deliverable content or artifact produced yet.",
            "independent_review_used": False,
            "invariant_notes": ["empty_output"],
            "deterministic_verified": det_verified,
        }

    is_independent = bool(
        evaluator_provider and executor_provider and evaluator_provider != executor_provider
    )
    want_review, review_reason = should_invoke_independent_review(
        objective,
        deterministic_verified=det_verified,
        has_artifacts=bool(artifacts),
        uncertainty="low" if det_verified is True else "medium",
    )

    if want_review and eval_runner is not None and evaluator_provider:
        criteria_json = json.dumps(eff_criteria, ensure_ascii=False, indent=2)
        artifact_json = json.dumps(artifacts, ensure_ascii=False)
        det_summary = (
            f"exit_code={verification_exit_code}, output={verification_output[:600]}"
            if verification_exit_code is not None
            else "none_executed"
        )
        eval_prompt = (
            "You are an independent goal-achievement evaluator. "
            "Judge whether the ORIGINAL OBJECTIVE has actually been achieved. "
            "Do NOT use process exit code, filename, or report length as completion proof. "
            "A message that only describes a plan, references an external plan file without delivering "
            "the requested substance, or leaves required parts undone MUST be classified as PLANNING "
            "or PARTIAL_PROGRESS (never COMPLETED_DELIVERABLE or VERIFIED_OUTCOME).\n\n"
            f"Original Objective:\n{str(objective.get('prompt') or '')[:2000]}\n\n"
            f"Acceptance Criteria:\n{criteria_json}\n\n"
            f"Referenced Local Artifacts (inspected):\n{artifact_json}\n\n"
            f"Independent Deterministic Verification:\n{det_summary}\n\n"
            f"Candidate Deliverable Output:\n{out[:4000]}\n\n"
            "Classify into exactly ONE stage:\n"
            "- PLANNING: only a plan, intent, or unexecuted steps\n"
            "- PARTIAL_PROGRESS: some criteria met, others missing/unverified\n"
            "- COMPLETED_DELIVERABLE: all required criteria met in actual content/artifacts, awaiting review\n"
            "- INDEPENDENTLY_REVIEWED: all required criteria met and independently reviewed, without deterministic/objective proof\n"
            "- VERIFIED_OUTCOME: all required criteria met AND backed by objective deterministic verification pass\n\n"
            "Return ONLY valid JSON:\n"
            '{"stage": "PLANNING|PARTIAL_PROGRESS|COMPLETED_DELIVERABLE|INDEPENDENTLY_REVIEWED|VERIFIED_OUTCOME", '
            '"criteria_results": [{"id": "c1", "met": true|false, "evidence": "...", "gap": "..."}], '
            '"unresolved_requirements": ["..."], '
            '"confidence": 0.0, '
            '"recommended_action": "accept|continue|replan|delegate|recover|escalate_blocked", '
            '"action_rationale": "..."}'
        )
        try:
            rc, r_out, _r_err = eval_runner(evaluator_provider, eval_prompt, repo_root, timeout_s)
            if rc == 0 and r_out:
                parsed = _normalize_eval_json(_extract_json_obj(r_out), eff_criteria)
                if parsed is not None:
                    stage, notes = _enforce_stage_invariants(
                        parsed["stage"],
                        eff_criteria,
                        parsed["criteria_results"],
                        parsed["unresolved_requirements"],
                        deterministic_verified=det_verified,
                        independent_reviewer=is_independent,
                        confidence=parsed["confidence"],
                    )
                    goal_met = stage in ("COMPLETED_DELIVERABLE", "INDEPENDENTLY_REVIEWED", "VERIFIED_OUTCOME")
                    return {
                        "stage": stage,
                        "goal_met": goal_met,
                        "independently_reviewed": stage in ("INDEPENDENTLY_REVIEWED", "VERIFIED_OUTCOME") and is_independent,
                        "verified": stage == "VERIFIED_OUTCOME",
                        "criteria": eff_criteria,
                        "criteria_results": parsed["criteria_results"],
                        "unresolved_requirements": parsed["unresolved_requirements"],
                        "artifacts": artifacts,
                        "confidence": parsed["confidence"],
                        "recommended_action": parsed["recommended_action"] if not notes else (
                            "continue" if stage in ("PLANNING", "PARTIAL_PROGRESS") else "accept"
                        ),
                        "action_rationale": parsed["action_rationale"],
                        "independent_review_used": True,
                        "independent_reviewer_provider": evaluator_provider,
                        "cross_provider_review": is_independent,
                        "review_reason": review_reason,
                        "invariant_notes": notes,
                        "deterministic_verified": det_verified,
                    }
        except Exception:
            pass

    # No model review ran (or review response invalid): NEVER fabricate VERIFIED_OUTCOME
    # unless a real deterministic verification command passed.
    if det_verified is True:
        stage = "VERIFIED_OUTCOME"
        cr = [{"id": c["id"], "met": True, "evidence": f"deterministic_verification_rc_0", "gap": ""} for c in eff_criteria]
        return {
            "stage": stage,
            "goal_met": True,
            "verified": True,
            "criteria": eff_criteria,
            "criteria_results": cr,
            "unresolved_requirements": [],
            "artifacts": artifacts,
            "confidence": 0.9,
            "recommended_action": "accept",
            "action_rationale": "Independent deterministic verification succeeded.",
            "independent_review_used": False,
            "review_reason": review_reason,
            "invariant_notes": [],
            "deterministic_verified": True,
        }

    # Unverified deliverable without independent review: fail conservative (never auto-verify!).
    return {
        "stage": "PARTIAL_PROGRESS" if (det_verified is False or exit_code not in (None, 0)) else "COMPLETED_DELIVERABLE",
        "goal_met": False,
        "independently_reviewed": False,
        "verified": False,
        "criteria": eff_criteria,
        "criteria_results": [
            {
                "id": c["id"],
                "met": det_verified is not False and exit_code in (None, 0),
                "evidence": "unreviewed_output" if exit_code in (None, 0) else "",
                "gap": "awaiting_independent_verification" if det_verified is not False else "deterministic_verification_failed",
            }
            for c in eff_criteria
        ],
        "unresolved_requirements": ["independent verification not yet completed"] if det_verified is not False else ["deterministic verification failed"],
        "artifacts": artifacts,
        "confidence": 0.35,
        "recommended_action": "recover" if det_verified is False else "continue",
        "action_rationale": "No independent model or deterministic verification available.",
        "independent_review_used": False,
        "review_reason": review_reason,
        "invariant_notes": ["conservative_unverified_fallback"],
        "deterministic_verified": det_verified,
    }


@dataclass
class ProgressTracker:
    """Adaptive resource & progress limit tracker preventing infinite retry loops."""

    max_attempts: int = 3
    max_budget_s: float = 600.0
    max_no_progress_streak: int = 2
    attempts: int = 0
    elapsed_s: float = 0.0
    best_stage_rank: int = -1
    best_met_count: int = -1
    best_unresolved_count: int = 10**9
    no_progress_streak: int = 0
    history: list[dict] = field(default_factory=list)

    def record(self, evaluation: dict, duration_s: float = 0.0) -> dict:
        self.attempts += 1
        self.elapsed_s += max(0.0, float(duration_s))
        stage = str(evaluation.get("stage") or "PLANNING")
        rank = _STAGE_RANK.get(stage, 0)
        met_count = sum(1 for c in (evaluation.get("criteria_results") or []) if c.get("met") is True)
        unresolved_count = len(evaluation.get("unresolved_requirements") or [])

        # Progress requires advancing stage rank OR meeting strictly more criteria
        # (dropping an unresolved item without meeting criteria must not reset stagnation).
        made_progress = (rank > self.best_stage_rank) or (met_count > self.best_met_count)
        if made_progress:
            self.best_stage_rank = max(self.best_stage_rank, rank)
            self.best_met_count = max(self.best_met_count, met_count)
            self.best_unresolved_count = min(self.best_unresolved_count, unresolved_count)
            self.no_progress_streak = 0
        else:
            self.no_progress_streak += 1

        snap = {
            "attempt": self.attempts,
            "stage": stage,
            "met_count": met_count,
            "unresolved_count": unresolved_count,
            "made_progress": made_progress,
            "no_progress_streak": self.no_progress_streak,
            "elapsed_s": round(self.elapsed_s, 2),
        }
        self.history.append(snap)
        return snap

    def decide_next_action(self, evaluation: dict) -> tuple[str, str]:
        """Choose next autonomous control action under adaptive progress & budget limits."""
        stage = str(evaluation.get("stage") or "PLANNING")
        rec = str(evaluation.get("recommended_action") or "continue").lower()

        if stage in ("VERIFIED_OUTCOME", "INDEPENDENTLY_REVIEWED"):
            return "accept", f"{stage.lower()}_achieved"
        if stage == "COMPLETED_DELIVERABLE" and not evaluation.get("unresolved_requirements"):
            return "accept", "deliverable_completed_awaiting_review"

        # Adaptive limits prevent infinite retries even when exit_code == 0.
        if self.elapsed_s >= self.max_budget_s:
            return "escalate_blocked", f"budget_exhausted:{self.elapsed_s:.1f}s>={self.max_budget_s:.1f}s"
        if self.attempts >= self.max_attempts:
            return "escalate_blocked", f"max_attempts_reached:{self.attempts}>={self.max_attempts}"
        if self.no_progress_streak >= self.max_no_progress_streak:
            if rec == "replan" and self.attempts < self.max_attempts:
                return "replan", "stagnation_triggers_replan"
            return "escalate_blocked", f"no_progress_streak:{self.no_progress_streak}"

        if rec in ("replan", "delegate", "recover", "continue"):
            if self.no_progress_streak == 1 and rec == "continue":
                return "replan", "single_stagnation_shift_strategy"
            return rec, f"evaluator_recommended:{rec}"
        if rec == "escalate_blocked":
            return "escalate_blocked", "evaluator_escalated"
        return "continue", "default_unmet_goal_continue"
