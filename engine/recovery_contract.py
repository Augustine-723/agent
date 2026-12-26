"""RI-004: General-purpose, capability-aware recovery contract for DuoAI runtimes.

Design invariants:
- Integrity hashes alone are insufficient: checkpoints must bind to task_id, input_version,
  context_fp, and optional partial artifact provenance.
- Never blindly retry non-idempotent tasks after an unfenced disconnect (prevents duplicate side effects).
- Supports all 5 recovery strategies:
  resume_checkpoint | safe_retry | reassign_host | replan | explicit_block
- Workload-agnostic; reuses existing dispatch17 / dual_host15 / runtime19 fencing semantics.
"""
import hashlib
import json
import os
from pathlib import Path

STRATEGIES = ("resume_checkpoint", "safe_retry", "reassign_host", "replan", "explicit_block")


def context_fingerprint(context_obj) -> str:
    body = json.dumps(context_obj or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(body).hexdigest()[:24]


def seal_checkpoint(ckpt_path: Path, *, task_id: str, input_version: str, context_obj,
                    step: int, state_obj, artifact_path: Path = None):
    """Atomically write an identity-bound, SHA-256-sealed checkpoint file."""
    art_sha = None
    art_str = None
    if artifact_path is not None:
        ap = Path(artifact_path)
        art_sha = hashlib.sha256(ap.read_bytes()).hexdigest()
        art_str = str(ap)
    payload = {
        "task_id": str(task_id),
        "input_version": str(input_version),
        "context_fp": context_fingerprint(context_obj),
        "last_step": int(step),
        "state": state_obj,
        "artifact_path": art_str,
        "artifact_sha256": art_sha,
    }
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    seal = hashlib.sha256(body).hexdigest()
    ckpt_path = Path(ckpt_path)
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = ckpt_path.with_name(f".{ckpt_path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"payload": payload, "sha256": seal}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ckpt_path)
    return seal


def verify_checkpoint(ckpt_path: Path, *, expected_task_id: str, expected_input_version: str,
                      expected_context_obj, quarantine=False):
    """Verify seal AND task/input/context/artifact bindings. Optionally quarantine invalid checkpoints."""
    p = Path(ckpt_path)
    if not p.is_file():
        return False, "missing_checkpoint", None
    try:
        envelope = json.loads(p.read_text(encoding="utf-8"))
        payload = envelope["payload"]
        seal = envelope["sha256"]
    except Exception:
        return _reject(p, "malformed_checkpoint", quarantine)

    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if hashlib.sha256(body).hexdigest() != seal:
        return _reject(p, "seal_mismatch", quarantine)
    if payload.get("task_id") != str(expected_task_id):
        return _reject(p, "task_id_mismatch", quarantine)
    if payload.get("input_version") != str(expected_input_version):
        return _reject(p, "input_version_mismatch", quarantine)
    if payload.get("context_fp") != context_fingerprint(expected_context_obj):
        return _reject(p, "context_fp_mismatch", quarantine)
    art_p = payload.get("artifact_path")
    art_sha = payload.get("artifact_sha256")
    if art_p or art_sha:
        if not art_p or not art_sha or not Path(art_p).is_file():
            return _reject(p, "artifact_missing", quarantine)
        if hashlib.sha256(Path(art_p).read_bytes()).hexdigest() != art_sha:
            return _reject(p, "artifact_hash_mismatch", quarantine)
    return True, "verified", payload


def _reject(path: Path, reason: str, quarantine: bool):
    if quarantine and path.is_file():
        os.replace(path, path.with_name(f"{path.name}.quarantined"))
    return False, reason, None


def choose_recovery_strategy(
    *,
    failure_kind: str,
    attempts: int,
    retry_limit: int,
    checkpoint_verified: bool = False,
    idempotent: bool = True,
    host_available: bool = True,
    alt_host_ready: bool = False,
    fenced: bool = True,
):
    """Select the safest valid recovery strategy without blindly retrying side-effecting work.

    Retry budget semantics: first run does NOT consume a retry (`attempts <= retry_limit`
    permits recovery, matching dispatch17._take() and dispatch17._finish()).
    """
    if int(attempts) > int(retry_limit):
        return {"strategy": "explicit_block", "reason": "retry_limit_exhausted"}

    # Protect against duplicate external side effects after an unfenced disconnect
    if not idempotent and not fenced:
        return {"strategy": "explicit_block", "reason": "duplicate_side_effect_risk_unfenced"}

    if failure_kind in ("tool_blocked", "missing_tool", "context_shift"):
        return {"strategy": "replan", "reason": f"capability_recovery_for_{failure_kind}"}

    if not host_available:
        if not fenced:
            return {"strategy": "explicit_block", "reason": "remote_host_unfenced"}
        if alt_host_ready and (checkpoint_verified or idempotent):
            return {"strategy": "reassign_host", "reason": "fenced_failover_to_ready_host"}
        return {"strategy": "explicit_block", "reason": "no_ready_host_available"}

    if checkpoint_verified:
        return {"strategy": "resume_checkpoint", "reason": "identity_bound_checkpoint_verified"}

    if idempotent and fenced:
        return {"strategy": "safe_retry", "reason": "idempotent_fenced_retry"}

    return {"strategy": "explicit_block", "reason": "cannot_safely_recover"}
