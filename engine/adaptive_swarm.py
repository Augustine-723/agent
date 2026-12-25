"""Hardened Adaptive Swarm Intelligence layer implementing ADR-S01 through ADR-S06.

Resolves all 7 independent review findings from ce8b04f:
1. choose_organization() never requests more agents than available_providers.
2. Provider exhaustion returns mode="waiting_for_providers" (never fakes deterministic sufficiency).
3. SQLiteAgentLeaseStore persists durable leases, concurrency caps, depth, and orphan recovery across restarts.
4. synthesize_collective_findings() validates objective receipts / callable verifiers instead of bare booleans.
5. promote_verified_lesson() integrates directly with experience_memory_bridge (real SQLite isolation & recall).
6. can_self_modify() canonicalizes paths via Path.resolve() + is_relative_to() against protected roots/files.
7. plan_execution() integrates directly with opportunistic_host.select_host() & runtime19 discovery.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid

import experience_memory_bridge as emb
import opportunistic_host as oh

EPISTEMIC_STATES = ("observation", "hypothesis", "reported_claim", "verified_finding", "superseded")
ORGANIZATIONS = ("deterministic", "single", "peer_review", "delegation", "swarm", "waiting_for_providers")
MEMORY_LAYERS = ("L0_working", "L1_episodic", "L2_project", "L3_semantic", "L4_procedural")

_PROTECTED_ROOTS = (
    Path("/home/augustine/.duo-research"),
    Path("/home/augustine/.config/systemd"),
    Path("/home/augustine/DuoAI-maturity-bench"),
    Path("/etc"),
    Path("/usr"),
)
_PROTECTED_BASENAMES = frozenset({
    "execution_policy.py",
    "studio.sqlite",
    "discord_companion.env",
    ".env",
    "duo-engine.service",
    "duo-scheduler.service",
})


def choose_organization(*, deterministic_capable=False, complexity=1, risk="low",
                        ambiguous=False, disputed=False, multi_domain=False,
                        available_providers=1):
    """ADR-S01: Return the simplest sufficient organization without exceeding available_providers."""
    avail = max(0, int(available_providers))
    if deterministic_capable and risk == "low" and not ambiguous and not disputed:
        return {"mode": "deterministic", "target_agents": 0, "reason": "deterministic_sufficient"}
    if avail == 0:
        return {"mode": "waiting_for_providers", "target_agents": 0, "reason": "no_model_providers_available"}
    if avail == 1:
        return {"mode": "single", "target_agents": 1, "reason": "single_provider_available"}
    if disputed or (multi_domain and risk == "high"):
        n = min(3, avail)
        return {"mode": "swarm" if n >= 3 else "peer_review", "target_agents": n, "reason": "disputed_or_high_risk_multi_domain"}
    if multi_domain:
        return {"mode": "delegation", "target_agents": min(2, avail), "reason": "multi_domain_decomposition"}
    if risk in ("medium", "high") or ambiguous or complexity >= 3:
        return {"mode": "peer_review", "target_agents": min(2, avail), "reason": "independent_critique_adds_value"}
    return {"mode": "single", "target_agents": 1, "reason": "single_agent_sufficient"}


def resolve_available_providers(discovery_payload):
    """ADR-S02: Extract live provider IDs dynamically (never permanently bind roles to one vendor)."""
    providers = (discovery_payload or {}).get("providers", {})
    out = []
    for name, info in providers.items():
        if isinstance(info, dict) and (info.get("installed") or info.get("via_agy")):
            out.append(name)
    return out


@dataclass
class AgentLease:
    agent_id: str
    role: str
    provider: str
    parent_id: str = None
    depth: int = 0
    pid: int = None
    state: str = "ACTIVE"


class SQLiteAgentLeaseStore:
    """ADR-S02: Restart-safe, atomic SQLite lease store enforcing max_concurrent, max_depth, and orphan recovery."""

    def __init__(self, db_path, *, max_concurrent=3, max_depth=1, stale_after_s=300.0):
        self.db_path = str(db_path)
        self.max_concurrent = int(max_concurrent)
        self.max_depth = int(max_depth)
        self.stale_after_s = float(stale_after_s)
        with self._connect() as con:
            con.execute(
                """CREATE TABLE IF NOT EXISTS agent_leases (
                    agent_id TEXT PRIMARY KEY,
                    role TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    parent_id TEXT,
                    depth INTEGER NOT NULL,
                    pid INTEGER,
                    state TEXT NOT NULL,
                    heartbeat_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    retired_at REAL
                )"""
            )

    def _connect(self):
        con = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)
        con.row_factory = sqlite3.Row
        return con

    def active_count(self):
        con = self._connect()
        try:
            return int(con.execute("SELECT COUNT(*) FROM agent_leases WHERE state='ACTIVE'").fetchone()[0])
        finally:
            con.close()

    def spawn(self, *, role, provider, parent_id=None, pid=None, now=None):
        ts = float(time.time() if now is None else now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            depth = 0
            if parent_id is not None:
                row = con.execute("SELECT depth, state FROM agent_leases WHERE agent_id=?", (str(parent_id),)).fetchone()
                if not row:
                    con.execute("ROLLBACK")
                    raise ValueError(f"unknown parent agent: {parent_id}")
                depth = int(row["depth"]) + 1
            if depth > self.max_depth:
                con.execute("ROLLBACK")
                raise PermissionError(f"recursive spawning blocked (depth {depth} > {self.max_depth})")
            active = int(con.execute("SELECT COUNT(*) FROM agent_leases WHERE state='ACTIVE'").fetchone()[0])
            if active >= self.max_concurrent:
                con.execute("ROLLBACK")
                raise RuntimeError(f"concurrency budget exhausted ({self.max_concurrent})")
            aid = f"ag-{uuid.uuid4().hex[:10]}"
            con.execute(
                """INSERT INTO agent_leases (agent_id, role, provider, parent_id, depth, pid, state, heartbeat_at, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)""",
                (aid, str(role), str(provider), parent_id, depth, pid, ts, ts),
            )
            con.execute("COMMIT")
            return AgentLease(agent_id=aid, role=str(role), provider=str(provider), parent_id=parent_id, depth=depth, pid=pid, state="ACTIVE")
        except Exception:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def heartbeat(self, agent_id, *, now=None):
        ts = float(time.time() if now is None else now)
        con = self._connect()
        try:
            cur = con.execute("UPDATE agent_leases SET heartbeat_at=? WHERE agent_id=? AND state='ACTIVE'", (ts, str(agent_id)))
            return cur.rowcount == 1
        finally:
            con.close()

    def retire(self, agent_id, *, state="RETIRED", now=None):
        ts = float(time.time() if now is None else now)
        con = self._connect()
        try:
            cur = con.execute(
                "UPDATE agent_leases SET state=?, retired_at=? WHERE agent_id=? AND state='ACTIVE'",
                (str(state), ts, str(agent_id)),
            )
            return cur.rowcount == 1
        finally:
            con.close()

    def recover_stale(self, *, now=None):
        """Mark crashed/orphaned leases whose heartbeat expired as STALE so slots are reclaimed safely."""
        cutoff = float(time.time() if now is None else now) - self.stale_after_s
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                "UPDATE agent_leases SET state='STALE', retired_at=? WHERE state='ACTIVE' AND heartbeat_at < ?",
                (cutoff + self.stale_after_s, cutoff),
            )
            n = cur.rowcount
            con.execute("COMMIT")
            return n
        except Exception:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()


def _verify_receipt(receipt):
    """Validate an objective verification receipt dict (exit_code==0, optional file sha256 match)."""
    if not isinstance(receipt, dict):
        return False, None
    if receipt.get("exit_code") != 0:
        return False, None
    # Reject tool/sandbox refusal markers even when exit_code == 0
    blob = str(receipt.get("stdout", "")).lower()
    if any(m in blob for m in ("sandbox blocked", "permission_denied", "couldn't read the files", "access request was rejected")):
        return False, None
    art_path = receipt.get("artifact_path")
    exp_sha = receipt.get("expected_sha256")
    if art_path and exp_sha:
        p = Path(art_path)
        if not p.is_file():
            return False, None
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        if actual != exp_sha:
            return False, None
    return True, {
        "kind": receipt.get("kind", "command"),
        "exit_code": 0,
        "artifact_sha256": exp_sha if art_path and exp_sha else None,
        "command": receipt.get("command"),
    }


def synthesize_collective_findings(findings, *, verification_receipt=None):
    """ADR-S03: Preserve disagreements; require a real validated receipt (never trust bare booleans)."""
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
    verified, checked_ev = _verify_receipt(verification_receipt)
    return {
        "n_findings": len(findings),
        "models_agreed": models_agreed,
        "consensus_conclusion": unique_conclusions[0] if len(unique_conclusions) == 1 else None,
        "disagreements": disagreements,
        "verified": verified,
        "epistemic_state": "verified_finding" if verified else ("reported_claim" if findings else "hypothesis"),
        "verification_evidence": checked_ev,
    }


def promote_verified_lesson(db, *, project_id, source_task_id, agent_id, execution_policy,
                            summary, verification_receipt, now=None):
    """ADR-S04: Persist a lesson into experience_memory_bridge ONLY if objective verification passed."""
    proj = str(project_id or "").strip()
    if not proj:
        raise ValueError("project_id is required for isolated collective memory")
    verified, ev = _verify_receipt(verification_receipt)
    if not verified:
        return False, "verification_required_before_promotion"
    emb.init_schema(db)
    ts = int(time.time() if now is None else now)
    cur = db.execute(
        """INSERT OR IGNORE INTO episodic_lessons
           (project_id, source_task_id, agent_id, execution_policy, outcome_state, reward, lesson_text, provenance_json, created_at)
           VALUES (?, ?, ?, ?, 'COMPLETED', 1.0, ?, ?, ?)""",
        (proj, str(source_task_id), str(agent_id), str(execution_policy), emb._redact(summary)[:300],
         json.dumps({"epistemic_state": "verified_finding", "verification": ev}, sort_keys=True), ts),
    )
    return cur.rowcount == 1, ("promoted" if cur.rowcount == 1 else "duplicate")


def can_self_modify(target_path, *, authorized_by_owner=False, allowed_root=None):
    """ADR-S06: Canonicalize path via resolve() + is_relative_to() against protected roots and basenames."""
    raw = str(target_path or "").strip()
    if not raw:
        return False, "empty_target"
    try:
        resolved = Path(raw).expanduser().resolve(strict=False)
    except Exception:
        return False, "invalid_path"
    if not authorized_by_owner:
        if resolved.name in _PROTECTED_BASENAMES:
            return False, "protected_control_plane_requires_owner_approval"
        for root in _PROTECTED_ROOTS:
            if resolved.is_relative_to(root):
                return False, "protected_root_requires_owner_approval"
    if allowed_root is not None:
        root_res = Path(allowed_root).expanduser().resolve(strict=False)
        if not resolved.is_relative_to(root_res):
            return False, "escapes_allowed_workspace"
    return True, "ok"


def plan_execution(*, hosts, discovery_payload, needs_gpu=False, deterministic_capable=False,
                   complexity=1, risk="low", ambiguous=False, disputed=False, multi_domain=False,
                   probe_fn=oh.probe_host_readiness):
    """ADR-S05: Unified resource-aware plan combining opportunistic_host + provider discovery + ADR-S01."""
    providers = resolve_available_providers(discovery_payload)
    org = choose_organization(
        deterministic_capable=deterministic_capable,
        complexity=complexity,
        risk=risk,
        ambiguous=ambiguous,
        disputed=disputed,
        multi_domain=multi_domain,
        available_providers=len(providers),
    )
    host_sel = oh.select_host(hosts, needs_gpu=needs_gpu, probe_fn=probe_fn)
    return {
        "organization": org,
        "available_providers": providers,
        "selected_host": host_sel["host"] if host_sel else None,
        "host_status": host_sel["status"] if host_sel else None,
    }
