"""Minimal stdio MCP server exposing ONLY specialized DuoAI research capabilities missing from Orca.

Does NOT duplicate Orca's native Git, terminal, PTY, agent dispatch, scheduling, or UI features.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from mcp.server.fastmcp import FastMCP

import dual_host15
import dual_worker15
import memory14
import orchestrator16 as orch
import research17 as store
import studio


def _check_managed(db, project_id):
    if not store.managed(db, project_id, time.time()):
        raise ValueError(f"project '{project_id}' is read-only or not managed by Duo research")


def server():
    mcp = FastMCP(
        "duo-research",
        instructions=(
            "Specialized scientific research tools for Orca (hypotheses, ML preflight, "
            "exclusive GPU leases, dual-host dispatch/watch/reconcile, artifact SHA-256 "
            "verification, baseline-vs-candidate evaluation, and FTS5 research memory). "
            "Use Orca native tools for Git, terminals, agents, and scheduling."
        ),
    )

    @mcp.tool()
    def research_status(project_id: str | None = None) -> dict:
        """Read-only summary of managed/read-only research projects, hypotheses, and dual-host runs."""
        with studio.db() as c:
            orch.init(c)
            dual_host15.init(c)
            if project_id:
                projs = c.execute(
                    "SELECT id,name,goal,mode,owner,metric_key,metric_op,target_value FROM orch_projects WHERE id=?",
                    (project_id,),
                ).fetchall()
                hyps = c.execute(
                    "SELECT id,statement,stage,status,updated FROM orch_hypotheses WHERE project_id=? ORDER BY updated DESC LIMIT 20",
                    (project_id,),
                ).fetchall()
            else:
                projs = c.execute(
                    "SELECT id,name,goal,mode,owner,metric_key,metric_op,target_value FROM orch_projects ORDER BY updated DESC LIMIT 50"
                ).fetchall()
                hyps = []
            runs = c.execute(
                "SELECT id,host,state,misses,updated,snapshot FROM dual_runs15 ORDER BY updated DESC LIMIT 50"
            ).fetchall()
        return {
            "projects": [
                dict(zip(("id", "name", "goal", "mode", "owner", "metric_key", "metric_op", "target_value"), r))
                for r in projs
            ],
            "hypotheses": [dict(zip(("id", "statement", "stage", "status", "updated"), r)) for r in hyps],
            "runs": [
                {"id": r[0], "host": r[1], "state": r[2], "misses": r[3], "updated": r[4],
                 "lease_token": (json.loads(r[5]) or {}).get("lease_token"),
                 "boot_id": (json.loads(r[5]) or {}).get("boot_id")}
                for r in runs
            ],
        }

    @mcp.tool()
    def research_hypothesis(
        project_id: str,
        statement: str,
        rationale: str = "",
        stage: str = "proposed",
    ) -> dict:
        """Record a structured research hypothesis for a Duo-managed project."""
        if not statement.strip() or len(statement) > 1000:
            raise ValueError("hypothesis statement must be 1..1000 characters")
        now = time.time()
        hid = hashlib.sha256(f"{project_id}:{statement.strip()}".encode()).hexdigest()[:16]
        with store.transaction() as db:
            orch.init(db)
            _check_managed(db, project_id)
            db.execute(
                """INSERT INTO orch_hypotheses(id,project_id,fingerprint,statement,stage,status,evidence_summary,created,updated)
                   VALUES(?,?,?,?,?,'active',?,?,?)
                   ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,evidence_summary=excluded.evidence_summary,updated=excluded.updated""",
                (hid, project_id, hid, statement.strip(), stage, rationale[:2000], now, now),
            )
            store.event(db, "hypothesis", {"id": hid, "stage": stage}, project_id)
        return {"id": hid, "project_id": project_id, "stage": stage, "status": "active"}

    @mcp.tool()
    def research_preflight(
        project_id: str,
        workdir: str,
        frozen: dict[str, str],
        artifacts: list[str],
        device: str | None = None,
        timeout_s: int = 300,
    ) -> dict:
        """Deterministic ML Experiment Preflight: verify ownership, frozen SHA-256 inputs, bounds, and GPU lock availability."""
        checks = []
        ok = True
        with store.transaction(write=False) as db:
            orch.init(db)
            try:
                _check_managed(db, project_id)
                checks.append({"check": "ownership", "ok": True})
            except ValueError as exc:
                checks.append({"check": "ownership", "ok": False, "detail": str(exc)})
                ok = False

        root = Path(workdir).expanduser()
        if not root.is_absolute() or not root.is_dir():
            checks.append({"check": "workdir", "ok": False, "detail": "absolute existing workdir required"})
            ok = False
        else:
            root = root.resolve()
            checks.append({"check": "workdir", "ok": True, "path": str(root)})
            for rel, expected in (frozen or {}).items():
                try:
                    fp = dual_worker15.safe(root, rel)
                    actual = dual_worker15.digest(fp)
                    match = actual == expected
                    checks.append({"check": f"frozen:{rel}", "ok": match, "actual_sha256": actual})
                    if not match:
                        ok = False
                except (OSError, ValueError) as exc:
                    checks.append({"check": f"frozen:{rel}", "ok": False, "detail": str(exc)})
                    ok = False

        if not artifacts or any(not isinstance(a, str) or not a.strip() for a in artifacts):
            checks.append({"check": "artifacts", "ok": False, "detail": "at least one required artifact path"})
            ok = False
        else:
            checks.append({"check": "artifacts", "ok": True, "count": len(artifacts)})

        timeout_ok = isinstance(timeout_s, int) and 1 <= timeout_s <= 86400
        checks.append({"check": "timeout_s", "ok": timeout_ok, "value": timeout_s})
        if not timeout_ok:
            ok = False

        if device is not None:
            lock_path = Path.home() / ".duo-gpu-locks" / f"{device}.lock"
            lease_path = lock_path.with_suffix(".lease.json")
            fd = dual_worker15.lock_handle(lock_path)
            if fd is None:
                holder = json.loads(lease_path.read_text()) if lease_path.is_file() else {}
                checks.append({"check": f"gpu_lock:{device}", "ok": False, "detail": "GPU_BUSY", "holder": holder})
                ok = False
            else:
                fd.close()
                checks.append({"check": f"gpu_lock:{device}", "ok": True, "detail": "AVAILABLE"})

        return {"ready": ok, "project_id": project_id, "checks": checks}

    @mcp.tool()
    def research_dispatch(run_id: str, profile: str) -> dict:
        """Dispatch an authorized experiment via dual_host15 with exclusive lease and idempotent fingerprint."""
        return dual_host15.dispatch(run_id, profile)

    @mcp.tool()
    def research_watch(topic: str) -> dict:
        """Single deterministic non-LLM watch tick (zero LLM tokens consumed)."""
        return dual_host15.watch(topic)

    @mcp.tool()
    def research_reconcile(run_id: str) -> dict:
        """Reconcile controller state against the worker (boot_id + lease_token) without re-launching."""
        return dual_host15.reconcile(run_id)

    @mcp.tool()
    def research_verify_artifact(run_id: str, name: str) -> dict:
        """Verify a completed run artifact's SHA-256 against the persisted dual_runs15 receipt."""
        with studio.db() as c:
            dual_host15.init(c)
            row = c.execute("SELECT spec,state,snapshot FROM dual_runs15 WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise ValueError("unknown run ID")
        spec, state, snap = json.loads(row[0]), row[1], json.loads(row[2])
        expected = (snap.get("artifacts") or {}).get(name)
        if not expected:
            raise ValueError(f"artifact '{name}' not in receipt (state={state})")
        run_dir = dual_worker15.safe(Path(spec["workdir"]).resolve(), "runs/" + run_id)
        path = dual_worker15.safe(run_dir, name)
        if path.is_symlink() or not path.is_file():
            raise ValueError("artifact missing or symlink rejected")
        actual_sha = dual_worker15.digest(path)
        actual_bytes = path.stat().st_size
        verified = actual_sha == expected["sha256"] and actual_bytes == expected["bytes"]
        return {
            "run_id": run_id,
            "name": name,
            "verified": verified,
            "expected_sha256": expected["sha256"],
            "actual_sha256": actual_sha,
            "bytes": actual_bytes,
        }

    @mcp.tool()
    def research_evaluate(
        baseline: float,
        candidate: float,
        op: str = ">=",
        min_delta: float = 0.0,
    ) -> dict:
        """Deterministic baseline-vs-candidate evaluation (IMPROVED, REGRESSED, STAGNATED)."""
        if op not in (">=", ">", "<=", "<"):
            raise ValueError("op must be one of >=, >, <=, <")
        delta = candidate - baseline
        improved_dir = delta if op in (">=", ">") else -delta
        if improved_dir > abs(min_delta):
            verdict = "IMPROVED"
        elif improved_dir < -abs(min_delta):
            verdict = "REGRESSED"
        else:
            verdict = "STAGNATED"
        return {"verdict": verdict, "baseline": baseline, "candidate": candidate, "delta": delta, "op": op}

    @mcp.tool()
    def research_memory_search(project_id: str, query: str, limit: int = 5) -> list:
        """Search project-scoped long-term research memory via FTS5 BM25 + RRF."""
        if not 1 <= limit <= 20:
            raise ValueError("limit must be 1..20")
        with store.transaction(write=False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='duo_memory14'").fetchone():
                return []
            return memory14.search_fts(db, project_id, query, limit=limit)

    return mcp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-state", default=os.environ.get("DUO_DEV_STATE"))
    parser.add_argument("--port", type=int, default=18772)
    args = parser.parse_args()
    if args.dev_state:
        studio.configure_development(args.dev_state, args.port)
    server().run(transport="stdio")


if __name__ == "__main__":
    main()
