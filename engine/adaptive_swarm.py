"""Thin Adaptive Swarm Intelligence layer implementing ADR-S01 through ADR-S06.

Reuses DuoAI's existing modules (runtime19, execution_policy, peer181, experience_memory_bridge,
opportunistic_host, autonomous_dev_loop) without introducing parallel runtimes or schedulers.
"""
from dataclasses import dataclass, field
import time
import uuid

EPISTEMIC_STATES = ("observation", "hypothesis", "reported_claim", "verified_finding", "superseded")
ORGANIZATIONS = ("deterministic", "single", "peer_review", "delegation", "swarm")
MEMORY_LAYERS = ("L0_working", "L1_episodic", "L2_project", "L3_semantic", "L4_procedural")
_PROTECTED_CONTROL_TARGETS = (
    "execution_policy.py",
    "studio.sqlite",
    "duo-engine.service",
    "discord_companion.env",
    ".env",
)


def choose_organization(*, deterministic_capable=False, complexity=1, risk="low",
                        ambiguous=False, disputed=False, multi_domain=False,
                        available_providers=1):
    """ADR-S01: Return the simplest sufficient organization for the task profile."""
    if deterministic_capable and risk == "low" and not ambiguous and not disputed:
        return {"mode": "deterministic", "target_agents": 0, "reason": "deterministic_sufficient"}
    if available_providers <= 0:
        return {"mode": "deterministic", "target_agents": 0, "reason": "no_model_providers_available"}
    if disputed or (multi_domain and risk == "high"):
        n = min(3, max(2, available_providers))
        return {"mode": "swarm" if n >= 3 else "peer_review", "target_agents": n, "reason": "disputed_or_high_risk_multi_domain"}
    if multi_domain:
        return {"mode": "delegation", "target_agents": min(2, available_providers), "reason": "multi_domain_decomposition"}
    if risk in ("medium", "high") or ambiguous:
        if available_providers >= 2:
            return {"mode": "peer_review", "target_agents": 2, "reason": "independent_critique_adds_value"}
        return {"mode": "single", "target_agents": 1, "reason": "single_provider_available"}
    if complexity >= 3 and available_providers >= 2:
        return {"mode": "peer_review", "target_agents": 2, "reason": "high_complexity_review"}
    return {"mode": "single", "target_agents": 1, "reason": "single_agent_sufficient"}


def resolve_available_providers(discovery_payload):
    """ADR-S02: Extract live provider IDs dynamically (never permanently bind roles to one vendor)."""
    providers = (discovery_payload or {}).get("providers", {})
    out = []
    for name, info in providers.items():
        if not isinstance(info, dict):
            continue
        if info.get("installed") or info.get("via_agy"):
            out.append(name)
    return out


@dataclass
class AgentLease:
    agent_id: str
    role: str
    provider: str
    parent_id: str = None
    depth: int = 0
    created_at: float = field(default_factory=time.time)
    retired: bool = False


class AgentLifecycleManager:
    """ADR-S02: Temporary, bounded, non-recursive agent lifecycle manager."""

    def __init__(self, *, max_concurrent=3, max_depth=1):
        self.max_concurrent = int(max_concurrent)
        self.max_depth = int(max_depth)
        self._leases = {}

    def active_count(self):
        return sum(1 for l in self._leases.values() if not l.retired)

    def spawn(self, *, role, provider, parent_id=None):
        depth = 0
        if parent_id is not None:
            parent = self._leases.get(parent_id)
            if parent is None:
                raise ValueError(f"unknown parent agent: {parent_id}")
            depth = parent.depth + 1
        if depth > self.max_depth:
            raise PermissionError(f"recursive spawning blocked (depth {depth} > {self.max_depth})")
        if self.active_count() >= self.max_concurrent:
            raise RuntimeError(f"concurrency budget exhausted ({self.max_concurrent})")
        aid = f"ag-{uuid.uuid4().hex[:10]}"
        lease = AgentLease(agent_id=aid, role=str(role), provider=str(provider), parent_id=parent_id, depth=depth)
        self._leases[aid] = lease
        return lease

    def retire(self, agent_id):
        lease = self._leases.get(agent_id)
        if lease is None:
            return False
        lease.retired = True
        return True

    def retire_all(self):
        for l in self._leases.values():
            l.retired = True


def synthesize_collective_findings(findings, *, objective_verified=False, verification_evidence=None):
    """ADR-S03: Preserve meaningful disagreements; never equate model agreement with objective truth."""
    conclusions = [str(f.get("conclusion", "")).strip() for f in findings if f.get("conclusion")]
    unique_conclusions = list(dict.fromkeys(conclusions))
    disagreements = []
    if len(unique_conclusions) > 1:
        for f in findings:
            disagreements.append({
                "provider": f.get("provider", "unknown"),
                "role": f.get("role", "reviewer"),
                "conclusion": str(f.get("conclusion", "")).strip(),
                "uncertainty": f.get("uncertainty"),
                "evidence_ref": f.get("evidence_ref"),
            })
    models_agreed = len(unique_conclusions) == 1 and len(conclusions) >= 2
    return {
        "n_findings": len(findings),
        "models_agreed": models_agreed,
        "consensus_conclusion": unique_conclusions[0] if len(unique_conclusions) == 1 else None,
        "disagreements": disagreements,
        # Hard invariant: agreement between models is NOT proof of correctness.
        "verified": bool(objective_verified and verification_evidence),
        "epistemic_state": "verified_finding" if (objective_verified and verification_evidence) else (
            "reported_claim" if findings else "hypothesis"
        ),
        "verification_evidence": verification_evidence if objective_verified else None,
    }


def tag_memory_record(project_id, *, layer, epistemic_state, content, source_ref):
    """ADR-S04: Validate layer & epistemic provenance before storing or promoting memory."""
    if not str(project_id or "").strip():
        raise ValueError("project_id is required for isolated collective memory")
    if layer not in MEMORY_LAYERS:
        raise ValueError(f"unknown memory layer: {layer}")
    if epistemic_state not in EPISTEMIC_STATES:
        raise ValueError(f"unknown epistemic state: {epistemic_state}")
    return {
        "project_id": str(project_id),
        "layer": layer,
        "epistemic_state": epistemic_state,
        "content": str(content),
        "source_ref": str(source_ref),
    }


def can_self_modify(target_path, *, authorized_by_owner=False):
    """ADR-S06: Deterministic gate preventing swarms from altering their own safety/control boundaries."""
    t = str(target_path or "").strip()
    if not t:
        return False, "empty_target"
    if any(p in t for p in _PROTECTED_CONTROL_TARGETS) and not authorized_by_owner:
        return False, "protected_control_plane_requires_owner_approval"
    return True, "ok"
