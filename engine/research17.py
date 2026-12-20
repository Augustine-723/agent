"""Persistent worker coordination. The worker owns execution and checkpoint I/O."""
import contextlib
import json
from pathlib import PurePosixPath
import re
import sqlite3
import time
import uuid

import orchestrator16 as orch
import preflight17
import research117
import studio

CAPACITY = ("cpu", "ram_mib", "disk_mib")
PROTECTED = "final_cc_2026"

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS research17_hosts (
        id TEXT PRIMARY KEY, session TEXT NOT NULL, state TEXT NOT NULL,
        reason TEXT NOT NULL, seen REAL NOT NULL, resources TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS research17_retired_sessions (
        host TEXT NOT NULL, session TEXT NOT NULL, PRIMARY KEY(host,session)
    )""",
    """CREATE TABLE IF NOT EXISTS research17_tasks (
        project TEXT NOT NULL, id TEXT NOT NULL, owner TEXT NOT NULL,
        state TEXT NOT NULL, priority INTEGER NOT NULL, fingerprint TEXT NOT NULL,
        spec TEXT NOT NULL, host TEXT, lease TEXT, gpu TEXT, checkpoint TEXT,
        attempts INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(project,id), UNIQUE(project,fingerprint)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS research17_gpu
        ON research17_tasks(host,gpu) WHERE lease IS NOT NULL AND gpu IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS research17_events (
        seq INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE,
        project TEXT, task TEXT, kind TEXT NOT NULL, body TEXT NOT NULL, at REAL NOT NULL
    )""",
)


@contextlib.contextmanager
def transaction(write=True):
    with studio.db() as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            for sql in SCHEMA:
                db.execute(sql)
        yield db


def event(db, kind, body, project=None, task=None, *, identity=None):
    fingerprint = research117.fingerprint([project, task, kind, body if identity is None else identity])
    inserted = db.execute(
        "INSERT OR IGNORE INTO research17_events(fingerprint,project,task,kind,body,at) VALUES(?,?,?,?,?,?)",
        (fingerprint, project, task, kind, json.dumps(body, allow_nan=False), time.time()),
    )
    return bool(inserted.rowcount)


def units(values, keys):
    result = {}
    for key in keys:
        value = values[key]
        if type(value) is not int or value < 0:
            raise ValueError(f"{key} requires a nonnegative integer")
        result[key] = value
    return result


def heartbeat(host, session, resources, intent="online", *, now=None):
    """Register a provisioned worker and reconcile lifecycle without expiring leases."""
    orch._safe_id(host)
    orch._safe_id(session)
    if intent not in {"online", "drain", "offline"}:
        raise ValueError("invalid worker intent")
    snapshot = units(resources, CAPACITY)
    snapshot["gpus"] = {}
    for gpu, data in resources["gpus"].items():
        orch._safe_id(gpu)
        if type(data["external_busy"]) is not bool:
            raise ValueError("external_busy must be boolean")
        snapshot["gpus"][gpu] = {**units(data, ("vram_mib",)), "external_busy": data["external_busy"]}
    now = time.time() if now is None else now
    with transaction() as db:
        previous = db.execute("SELECT * FROM research17_hosts WHERE id=?", (host,)).fetchone()
        if db.execute("SELECT 1 FROM research17_retired_sessions WHERE host=? AND session=?",
                      (host, session)).fetchone():
            raise ValueError("worker session was superseded")
        running = db.execute("SELECT 1 FROM research17_tasks WHERE host=? AND lease IS NOT NULL", (host,)).fetchone()
        if intent == "offline" and running:
            raise ValueError("resolve active leases before marking expected offline")
        if running and previous["state"] == "UNEXPECTED_OFFLINE" and previous["session"] == session:
            raise ValueError("use a fresh worker session after a heartbeat timeout")
        if previous and previous["session"] != session:
            db.execute("INSERT INTO research17_retired_sessions VALUES(?,?)", (host, previous["session"]))
            if running:
                db.execute("UPDATE research17_tasks SET state='reconciling',reason='worker session changed' WHERE host=? AND lease IS NOT NULL", (host,))
        unresolved = db.execute("SELECT 1 FROM research17_tasks WHERE host=? AND state='reconciling'", (host,)).fetchone()
        state, reason = {
            "offline": ("EXPECTED_OFFLINE", "worker confirmed shutdown"),
            "drain": ("DRAINING", "worker requested drain"),
            "online": ("RECOVERING", "checkpoint and lease verification required") if unresolved else
                      ("BUSY", "active lease") if running else ("ONLINE", "worker heartbeat"),
        }[intent]
        db.execute("INSERT OR REPLACE INTO research17_hosts VALUES(?,?,?,?,?,?)",
                   (host, session, state, reason, now, json.dumps(snapshot)))
        if not previous or previous["state"] != state:
            event(db, "host_state", dict(host=host, state=state, reason=reason), identity=[host, session, now, state])
        return state


def tick(*, now=None, timeout=180):
    now = time.time() if now is None else now
    with transaction() as db:
        stale = db.execute(
            "SELECT * FROM research17_hosts WHERE seen<? AND state NOT IN ('EXPECTED_OFFLINE','UNEXPECTED_OFFLINE')",
            (now - timeout,),
        ).fetchall()
        for host in stale:
            db.execute("UPDATE research17_hosts SET state='UNEXPECTED_OFFLINE',reason='heartbeat expired' WHERE id=?", (host["id"],))
            db.execute("UPDATE research17_tasks SET state='reconciling',reason='heartbeat expired' WHERE host=? AND lease IS NOT NULL", (host["id"],))
            event(db, "host_state", dict(host=host["id"], state="UNEXPECTED_OFFLINE"),
                  identity=[host["id"], host["session"], host["seen"], "timeout"])
        return {"expired_hosts": len(stale)}


def managed(db, project, now):
    if project.casefold() == PROTECTED:
        return False
    return bool(db.execute(
        """SELECT 1 FROM orch_projects WHERE id=? AND mode='managed' AND owner='duo'
           AND NOT EXISTS (SELECT 1 FROM orch_locks WHERE lock_key=?
                           AND owner_kind!='duo' AND (expires_at IS NULL OR expires_at>?))""",
        (project, "project:" + project, now),
    ).fetchone())


def enqueue(project, task, *, command, resources, dependencies=(), priority=50, max_attempts=2, evidence=None, design=None):
    orch._safe_id(task)
    if not isinstance(command, list) or not command or any(not isinstance(arg, str) or not arg or "\0" in arg for arg in command):
        raise ValueError("command must be a nonempty argument vector")
    if type(max_attempts) is not int or not 1 <= max_attempts <= 5 or type(priority) is not int:
        raise ValueError("invalid priority or retry budget")
    spec = dict(command=command, resources=units(resources, (*CAPACITY, "vram_mib")),
                dependencies=sorted(set(dependencies)), max_attempts=max_attempts, evidence=evidence)
    if design is not None:
        spec["design"] = preflight17.validate(design, spec["resources"])["design"]
    fingerprint = research117.fingerprint(spec)
    with transaction() as db:
        orch.init(db)
        if not managed(db, project, time.time()):
            raise ValueError("project requires Duo ownership and managed mode")
        existing = db.execute("SELECT id FROM research17_tasks WHERE project=? AND fingerprint=?", (project, fingerprint)).fetchone()
        if existing:
            return existing["id"]
        for dependency in spec["dependencies"]:
            if not db.execute("SELECT 1 FROM research17_tasks WHERE project=? AND id=?", (project, dependency)).fetchone():
                raise ValueError("dependency must already exist in the same project")
        db.execute(
            """INSERT INTO research17_tasks(project,id,owner,state,priority,fingerprint,spec)
               VALUES(?,?,'duo','queued',?,?,?)""",
            (project, task, priority, fingerprint, json.dumps(spec, allow_nan=False)),
        )
        event(db, "queued", {"priority": priority}, project, task)
        return task


def worker(db, host, session):
    row = db.execute("SELECT * FROM research17_hosts WHERE id=? AND session=?", (host, session)).fetchone()
    if not row:
        raise ValueError("unknown worker session")
    return row


def claim(host, session, *, now=None, project=None, task=None):
    now = time.time() if now is None else now
    with transaction() as db:
        orch.init(db)
        node = worker(db, host, session)
        if node["state"] not in {"ONLINE", "BUSY"} or node["seen"] < now - 180:
            return None
        supply = json.loads(node["resources"])
        leases = db.execute("SELECT spec,gpu FROM research17_tasks WHERE host=? AND lease IS NOT NULL", (host,)).fetchall()
        occupied = {row["gpu"] for row in leases}
        for row in leases:
            requirements = json.loads(row["spec"])["resources"]
            for key in CAPACITY:
                supply[key] -= requirements[key]
        if task is not None and project is None:
            raise ValueError("task claim requires a project")
        candidates = db.execute(
            """SELECT * FROM research17_tasks WHERE state='queued'
               AND (? IS NULL OR project=?) AND (? IS NULL OR id=?) ORDER BY priority DESC,rowid""",
            (project, project, task, task),
        ).fetchall()
        for row in candidates:
            project, task = row["project"], row["id"]
            if not managed(db, project, now):
                continue
            spec = json.loads(row["spec"])
            dependencies = [db.execute("SELECT state FROM research17_tasks WHERE project=? AND id=?", (project, dep)).fetchone()[0]
                            for dep in spec["dependencies"]]
            requirements = spec["resources"]
            gpu = next((name for name, device in sorted(supply["gpus"].items())
                        if name not in occupied and not device["external_busy"]
                        and device["vram_mib"] >= requirements["vram_mib"]), None) if requirements["vram_mib"] else None
            legacy_lock = db.execute(
                """SELECT 1 FROM orch_locks WHERE lock_key IN (?,?)
                   AND (expires_at IS NULL OR expires_at>?)""",
                ("gpu:" + host, f"gpu:{host}:{gpu}", now),
            ).fetchone() if requirements["vram_mib"] else None
            if any(state != "completed" for state in dependencies):
                reason = "dependency failed" if "blocked" in dependencies else "waiting for dependencies"
            elif any(requirements[key] > supply[key] for key in CAPACITY) or (requirements["vram_mib"] and (gpu is None or legacy_lock)):
                reason = "worker resources unavailable"
            else:
                lease = uuid.uuid4().hex
                db.execute("""UPDATE research17_tasks SET state='leased',host=?,gpu=?,lease=?,
                              attempts=attempts+1,reason='' WHERE project=? AND id=?""", (host, gpu, lease, project, task))
                db.execute("UPDATE research17_hosts SET state='BUSY',reason='active lease' WHERE id=?", (host,))
                if gpu is not None:
                    db.execute(
                        """INSERT OR REPLACE INTO orch_locks
                           (lock_key,owner_kind,owner_id,task_id,host_id,acquired_at,expires_at,note)
                           VALUES(?,'duo',?,?,?,?,NULL,'v17 worker lease')""",
                        ("gpu:" + host, "v17:" + lease, task, host, now),
                    )
                event(db, "launch", {"host": host, "gpu": gpu}, project, task, identity=lease)
                return dict(project=project, task=task, lease=lease, gpu=gpu, spec=spec, checkpoint=decode_checkpoint(row["checkpoint"]))
            db.execute("UPDATE research17_tasks SET reason=? WHERE project=? AND id=?", (reason, project, task))
    return None


def pending(host, session):
    """List the worker's live leases so it can reconcile before starting anything."""
    with transaction(write=False) as db:
        worker(db, host, session)
        return [dict(row) | {"checkpoint": decode_checkpoint(row["checkpoint"])} for row in db.execute(
            """SELECT project,id,lease,state,gpu,checkpoint,reason
               FROM research17_tasks WHERE host=? AND lease IS NOT NULL ORDER BY rowid""", (host,))]


def decode_checkpoint(value):
    return json.loads(value) if value and value.startswith("{") else value


def verified_checkpoint(checkpoint):
    return (isinstance(checkpoint, dict) and isinstance(checkpoint.get("path"), str)
            and bool(checkpoint["path"]) and not PurePosixPath(checkpoint["path"]).is_absolute()
            and ".." not in PurePosixPath(checkpoint["path"]).parts
            and isinstance(checkpoint.get("sha256"), str)
            and bool(re.fullmatch(r"[0-9a-f]{64}", checkpoint["sha256"]))
            and type(checkpoint.get("bytes")) is int and checkpoint["bytes"] >= 0)


def report(project, task, host, session, lease, status, *, checkpoint=None, result=None):
    if not lease or status not in {"running", "completed", "failed", "verified_stopped"}:
        raise ValueError("invalid lease report")
    if checkpoint is not None and not verified_checkpoint(checkpoint):
        raise ValueError("checkpoint requires its scratch-relative path, size, and checksum")
    if status == "verified_stopped" and checkpoint is None:
        raise ValueError("checkpoint verification is required")
    stored_checkpoint = json.dumps(checkpoint, sort_keys=True) if checkpoint is not None else None
    with transaction() as db:
        node = worker(db, host, session)
        row = db.execute("SELECT * FROM research17_tasks WHERE project=? AND id=?", (project, task)).fetchone()
        body = dict(status=status, checkpoint=checkpoint, result=result)
        identity = [lease, session, body]
        fingerprint = research117.fingerprint([project, task, "watch", identity])
        if db.execute("SELECT 1 FROM research17_events WHERE fingerprint=?", (fingerprint,)).fetchone():
            return "duplicate"
        if not row or row["host"] != host or row["lease"] != lease:
            raise ValueError("task lease mismatch")
        if node["state"] in {"EXPECTED_OFFLINE", "UNEXPECTED_OFFLINE"}:
            raise ValueError("worker heartbeat required")
        if row["state"] == "reconciling" and status not in {"verified_stopped", "running", "completed"}:
            raise ValueError("verify execution or checkpoint during recovery")
        if row["state"] == "reconciling" and not checkpoint:
            raise ValueError("checkpoint verification is required during recovery")
        if event(db, "watch", body, project, task, identity=identity):
            if status in {"failed", "verified_stopped"}:
                state = "queued" if row["attempts"] < json.loads(row["spec"])["max_attempts"] else "blocked"
            else:
                state = status
            active = state == "running"
            db.execute(
                """UPDATE research17_tasks SET state=?,checkpoint=coalesce(?,checkpoint),lease=?,gpu=?,reason=?
                   WHERE project=? AND id=?""",
                (state, stored_checkpoint, lease if active else None, row["gpu"] if active else None,
                 "retry budget exhausted" if state == "blocked" else "", project, task),
            )
            if not active and row["gpu"] is not None:
                db.execute("DELETE FROM orch_locks WHERE lock_key=? AND owner_id=?",
                           ("gpu:" + host, "v17:" + lease))
            if status == "completed":
                event(db, "experiment_evaluate", {"result": result, "checkpoint": checkpoint}, project, task, identity=lease)
                event(db, "decide", {"next": "review experiment evidence"}, project, task, identity=lease)
            return state


def snapshot():
    with transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='research17_hosts'").fetchone():
            return {"hosts": [], "tasks": [], "events": []}
        return {
            "hosts": [dict(row) for row in db.execute("SELECT id,state,reason,seen FROM research17_hosts ORDER BY id")],
            "tasks": [dict(row) for row in db.execute(
                "SELECT project,id,owner,state,host,attempts,reason FROM research17_tasks ORDER BY rowid DESC LIMIT 100")],
            "events": [dict(row) for row in db.execute(
                "SELECT seq,project,task,kind,body,at FROM research17_events ORDER BY seq DESC LIMIT 50")],
        }
