"""Agent-neutral collaboration records for trusted local operator integrations."""
import json
import shutil
import subprocess
import time

import orchestrator16 as orch
import research17
import research117


def capabilities():
    checks = {
        "codex": {"non_interactive": ("exec", "--help", "--output-schema"),
                  "structured_events": ("exec", "--help", "--json"),
                  "resume": ("exec", "resume", "--help", "SESSION_ID"),
                  "sandbox": ("exec", "--help", "read-only")},
        "agy": {"non_interactive": ("--help", "--print"),
                "structured_events": ("--help", "--json-schema"),
                "resume": ("--help", "--conversation"),
                "sandbox": ("--help", "--sandbox"),
                "quota": ("usage", "--help", "--json")},
    }

    def probe(exe, arguments):
        try:
            result = subprocess.run([exe, *arguments], capture_output=True, text=True, timeout=5,
                                    stdin=subprocess.DEVNULL)
            return result.stdout + result.stderr if result.returncode == 0 or "--help" in arguments else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    output = {}
    for agent, features in checks.items():
        exe = shutil.which(agent)
        if not exe:
            output[agent] = {"installed": False}
            continue
        help_text = {args: probe(exe, args) for args in {check[:-1] for check in features.values()}}
        output[agent] = {
            "installed": True, "version": probe(exe, ("--version",)).strip()[:100],
            **{feature: check[-1] in help_text[check[:-1]] for feature, check in features.items()},
            "session_strategy": "fresh process plus persisted context handoff",
        }
    return output


def register(project, task, agent, reference, *, context=None):
    """Register an external task without signaling or controlling its agent."""
    orch._safe_id(task)
    orch._safe_id(agent)
    orch.get_project(project)
    spec = dict(reference=reference, context=context)
    fingerprint = research117.fingerprint([agent, reference])
    with research17.transaction() as db:
        existing = db.execute("SELECT id FROM research17_tasks WHERE project=? AND fingerprint=?",
                              (project, fingerprint)).fetchone()
        if existing:
            return existing["id"]
        db.execute(
            """INSERT INTO research17_tasks(project,id,owner,state,priority,fingerprint,spec)
               VALUES(?,?,?,'observed',0,?,?)""",
            (project, task, agent, fingerprint, json.dumps(spec, allow_nan=False)),
        )
        research17.event(db, "external_registered", {"agent": agent}, project, task)
        return task


def observe(project, task, owner, *, observation, result=None):
    with research17.transaction() as db:
        row = db.execute("SELECT owner,state FROM research17_tasks WHERE project=? AND id=?",
                         (project, task)).fetchone()
        if not row or row["owner"] != owner or row["state"] not in {"observed", "handover_pending"}:
            raise ValueError("external task ownership mismatch")
        return research17.event(db, "external_observation", dict(observation=observation, result=result), project, task)


def handover(project, task, owner, recipient, *, approve=False, context=None):
    """An operator records an offer, then explicit approval from the intended recipient."""
    orch._safe_id(recipient)
    with research17.transaction() as db:
        orch.init(db)
        if not research17.managed(db, project, time.time()):
            raise ValueError("handover requires a managed project")
        row = db.execute("SELECT * FROM research17_tasks WHERE project=? AND id=?", (project, task)).fetchone()
        if not row or row["owner"] != owner or row["lease"] or owner == recipient:
            raise ValueError("task ownership mismatch")
        spec = json.loads(row["spec"])
        if approve:
            if row["state"] != "handover_pending" or spec["offer"]["recipient"] != recipient:
                raise ValueError("handover requires a matching pending offer")
            db.execute("UPDATE research17_tasks SET owner=?,state='observed',reason='' WHERE project=? AND id=?",
                       (recipient, project, task))
            kind = "handover_approved"
            body = spec["offer"]
        else:
            if row["state"] != "observed":
                raise ValueError("task is not available for handover")
            body = {"owner": owner, "recipient": recipient, "context": context, "offer": time.time_ns()}
            spec["offer"] = body
            db.execute("UPDATE research17_tasks SET state='handover_pending',spec=?,reason=? WHERE project=? AND id=?",
                       (json.dumps(spec, allow_nan=False), "awaiting recipient approval", project, task))
            kind = "handover_requested"
        return research17.event(db, kind, body, project, task)
