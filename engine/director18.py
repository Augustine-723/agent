"""Persistent, evidence-gated research director for the isolated CPU ML sandbox."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

import dispatch17
import orchestrator16 as orch
import preflight17
import remote18
import research17 as store
import studio
import training18 as training
import worker17

RESOURCE = {"cpu": 1, "ram_mib": 256, "disk_mib": 128, "vram_mib": 0}
BASELINE = """def fit(xs, ys, seed, steps):
    a = b = bias = 0.0
    for _ in range(steps):
        da = db = dc = 0.0
        for (x, y), target in zip(xs, ys):
            error = a * x + b * y + bias - target
            da += error * x
            db += error * y
            dc += error
        scale = 0.05 / len(xs)
        a -= scale * da
        b -= scale * db
        bias -= scale * dc
    return [a, b, bias]
"""
METHODS = {"baseline", "single_factor", "multi_factor", "ablation"}
REVIEW_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"finding": {"type": "string"}, "next_step": {"type": "string"},
                   "verdict": {"type": "string", "enum": ["promote", "hold"]}},
    "required": ["finding", "next_step", "verdict"],
}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {key: {"type": "string"} for key in ("finding", "next_step", "source")},
    "required": ["finding", "next_step", "source"],
}
TABLE = """CREATE TABLE IF NOT EXISTS director18 (
    project TEXT NOT NULL, id TEXT NOT NULL, round INTEGER NOT NULL, phase TEXT NOT NULL,
    payload TEXT NOT NULL, claim TEXT, expires REAL,
    PRIMARY KEY(project,id), UNIQUE(project,round)
)"""
TERMINAL = {"COMPLETED", "BLOCKED", "STOPPED"}


class Deferred(ValueError):
    """A resource constraint that can clear without changing the experiment."""



def update(db, row, phase, **changes):
    payload = json.loads(row["payload"]) | changes
    db.execute("UPDATE director18 SET phase=?,payload=?,claim=NULL,expires=NULL WHERE project=? AND id=?",
               (phase, json.dumps(payload, allow_nan=False), row["project"], row["id"]))
    store.event(db, phase.lower(), {key: value for key, value in changes.items() if key != "source"},
                row["project"], row["id"], identity=[phase, changes])


def pilot(project, *, rounds=3, mode="AUTONOMOUS", minimum_improvement=0.005, ssh_alias=None):
    orch._safe_id(project)
    if project.casefold() == store.PROTECTED:
        raise ValueError("Intersection is excluded")
    if mode not in {"MANUAL", "SUPERVISED", "AUTONOMOUS"} or not 0 <= rounds <= 8:
        raise ValueError("invalid execution mode or round budget")
    if not 0 < minimum_improvement < 0.5:
        raise ValueError("invalid promotion threshold")
    with store.transaction() as db:
        orch.init(db)
        db.execute(TABLE)
        if db.execute("SELECT 1 FROM orch_projects WHERE id=?", (project,)).fetchone():
            raise ValueError("use a fresh sandbox project")
        config = {"director18": {"mode": mode, "rounds": rounds, "min_improvement": minimum_improvement, "ssh_alias": ssh_alias}}
        now = time.time()
        db.execute("""INSERT INTO orch_projects(id,name,goal,metric_key,metric_op,target_value,mode,owner,config,created,updated)
                      VALUES(?,?,?,'mean_mse','<=',0.005,'managed','duo',?,?,?)""",
                   (project, project, "Compare linear-regression training methods on synthetic paired seeds.",
                    json.dumps(config), now, now))
        row = {"project": project, "id": uuid.uuid4().hex, "round": 0}
        phase = {"MANUAL": "STOPPED", "SUPERVISED": "WAIT_APPROVAL", "AUTONOMOUS": "STAGE"}[mode]
        db.execute("INSERT INTO director18(project,id,round,phase,payload) VALUES(?,?,0,?,?)",
                   (project, row["id"], phase, json.dumps({"method": "baseline", "source": BASELINE, "ssh_alias": ssh_alias})))
        store.event(db, "observe", {"evidence": "fixed synthetic regression dataset"}, project, row["id"])
    return row


def approve(project, task):
    with store.transaction() as db:
        row = db.execute("SELECT * FROM director18 WHERE project=? AND id=?", (project, task)).fetchone()
        if not row or row["phase"] != "WAIT_APPROVAL" or not store.managed(db, project, time.time()):
            raise ValueError("task is not awaiting experiment approval")
        update(db, row, "STAGE" if row["round"] == 0 else "ENGINEER", approval="approved")


def job_path(project, task):
    # Paths use a digest instead of project names, which may contain separators in v16.
    digest = hashlib.sha256(project.encode()).hexdigest()[:24]
    return studio.ROOT / "director18" / digest / task


def stage(row, payload):
    if payload["method"] not in METHODS:
        raise ValueError("unknown experiment method")
    job = job_path(row["project"], row["id"])
    job.mkdir(parents=True, exist_ok=True)
    repo = job.parent / "repo"
    worktree = job / "worktree"
    if not repo.is_dir():
        repo.mkdir()
        training.git(repo, "init", "-q")
        training.git(repo, "commit", "--allow-empty", "-qm", "Initialize isolated ML scratch repository")
    if not worktree.is_dir():
        training.git(repo, "worktree", "add", "--detach", str(worktree), "HEAD")
    source = payload["source"].strip() + "\n"
    if len(source) > 4000:
        raise ValueError("candidate exceeds source budget")
    compile(source, "candidate.py", "exec")
    (worktree / "candidate.py").write_text(source, encoding="utf-8")
    training.git(worktree, "add", "candidate.py")
    if training.git(worktree, "status", "--porcelain"):
        training.git(worktree, "commit", "-qm", "Implement " + payload["method"])
    revision = training.git(worktree, "rev-parse", "HEAD")
    digest = hashlib.sha256(source.encode()).hexdigest()
    design = {"hypothesis": payload.get("finding", "Reference gradient descent establishes baseline"),
              "baseline": "full-batch gradient descent", "dataset_split": "train 24,42; held-out 85,103",
              "metric": "paired held-out MSE", "seeds": list(training.TRAIN_SEEDS),
              "promotion_gate": "paired MSE improves, independent review, no contract failure",
              "budget_seconds": 30, "complexity": 1 if payload["method"] == "baseline" else 2,
              "supporting_evidence": payload.get("evidence")}
    preflight17.validate(design, RESOURCE)
    spec = {"task": row["id"], "commit": revision, "source_sha256": digest, "steps": 35,
            "runtime": training.runtime_image(), "timeout": 30}
    training.atomic_json(job / "job.json", spec)
    return {"version": revision, "source_sha256": digest, "runtime": spec["runtime"], "design": design, "resources": RESOURCE}


def plan(db, row, payload, policy):
    history = db.execute("SELECT id,round,payload FROM director18 WHERE project=? AND phase='COMPLETED' ORDER BY round",
                         (row["project"],)).fetchall()
    summary = []
    for item in history:
        data = json.loads(item["payload"])
        result = data.get("result", {})
        summary.append({"experiment": item["id"], "method": data["method"], "version": data.get("version"),
                        "metrics": result.get("metrics"), "failure": data.get("failure"),
                        "review": (data.get("review") or {}).get("finding", "")[:500],
                        "suggestion": (data.get("review") or {}).get("next_step", "")[:500]})
    next_round = row["round"] + 1
    if next_round > policy["rounds"]:
        return "experiment budget exhausted"
    successes = [item for item in summary if item["metrics"]]
    if not successes:
        return "no validated baseline"
    if len(successes) >= 4 and all(
        item["metrics"]["mean_mse"] >= successes[-4]["metrics"]["mean_mse"] * (1 - policy["min_improvement"])
        for item in successes[-3:]
    ):
        return "three experiments without material improvement"
    if next_round > 3 and min(item["metrics"]["mean_mse"] for item in successes) <= 0.005:
        return "target reached and initial investigation completed"
    method = ("single_factor", "multi_factor", "ablation")[(next_round - 1) % 3]
    task = uuid.uuid4().hex
    phase = {"MANUAL": "STOPPED", "SUPERVISED": "WAIT_APPROVAL", "AUTONOMOUS": "ENGINEER"}[policy["mode"]]
    context = {"method": method, "evidence": summary[-4:], "parent": row["id"], "resources": RESOURCE,
               "reference_implementation": payload.get("source") if method == "ablation" else None,
               "ssh_alias": policy.get("ssh_alias"),
               "failure_clusters": {kind: sum(1 for item in summary if (item["failure"] or "").startswith(kind))
                                    for kind in ("candidate contract", "training timeout", "SSH transport")},
               "goal": "Improve paired held-out MSE with bounded, independently reviewed changes."}
    db.execute("INSERT INTO director18(project,id,round,phase,payload) VALUES(?,?,?,?,?)",
               (row["project"], task, next_round, phase, json.dumps(context)))
    store.event(db, "hypothesize", {"method": method, "evidence_ids": [item["experiment"] for item in summary[-4:]]},
                row["project"], task)
    return {"next": task, "method": method, "phase": phase}


def invoke(payload, *, role, available):
    agents = ("codex", "agy") if role == "ENGINEER" else ("agy", "codex")
    author = payload.get("engineer", {}).get("agent")
    preferred = sorted(agents, key=lambda item: item == payload.get("failed_agent"))
    agent = next((item for item in preferred if available.get(item) and (role != "REVIEW" or item != author)), None)
    # A failed external review can use a fresh process from the same provider if no
    # different healthy reviewer remains. Record the provider relationship in evidence.
    if role == "REVIEW" and available.get(author) and payload.get("failed_agent") != author and payload.get("agent_failures", 0):
        agent = author
    if not agent:
        return None
    context = {"deadline": None, "research": {key: payload[key] for key in
               ("method", "evidence", "resources", "result", "source", "finding", "failure_clusters", "reference_implementation") if key in payload}}
    if role == "ENGINEER":
        prompt = ("Write candidate.py for the specified experiment family and explain the hypothesis. "
                  "Return complete Python source as source. Implement fit(xs, ys, seed, steps) -> [a,b,bias]. "
                  "Train from supplied data using the prescribed step count. Standard library only. "
                  "The model is a*x+b*y+bias. The baseline uses batch gradient descent at 0.05. "
                  "Use only allowed inputs. State changed factors and expected failure modes. "
                  "For ablation, remove exactly one factor from the supplied reference implementation.")
        schema = SCHEMA
    else:
        prompt = ("Independently review the implementation and held-out paired MSE. "
                  "Identify confounds or improvements. Explain whether the measured change should be promoted. "
                  "Propose the next controlled experiment. Use verdict promote only if the measured result "
                  "supports adoption despite confounds; otherwise use hold. Keep each field under 1200 characters. "
                  'Return only {"finding":"...","next_step":"...","verdict":"hold or promote"} with the chosen verdict.')
        schema = REVIEW_SCHEMA
    result, session, reason, code = dispatch17.execute_cli(
        {"agent_id": agent, "timeout": 150, "context": json.dumps(context), "prompt": prompt}, response_schema=schema)
    return {"result": result, "session": session, "reason": reason, "exit_code": code, "agent": agent,
            "provider_diverse": role == "REVIEW" and agent != author}


def gpu_free():
    # The shipped pilot reserves CPU only. This sampling is still useful for the monitor.
    return worker17.sample(studio.ROOT)


def launch(row, payload):
    project, task = row["project"], row["id"]
    job = job_path(project, task)
    if (job / "receipt.json").exists() or (job / "started").exists():
        return
    alias = payload.get("ssh_alias")
    if alias:
        try:
            snapshot = remote18.request(alias, {"action": "probe"})
        except ValueError as error:
            raise Deferred(str(error)) from None
        if snapshot["external_training"]:
            raise Deferred("remote worker has external training activity")
        host, session = "v18-ssh-" + alias, snapshot["boot"]
    else:
        snapshot = gpu_free()
        host, session = "v18-sandbox-cpu", "v18-sandbox"
    if min(snapshot[key] - RESOURCE[key] for key in ("cpu", "ram_mib", "disk_mib")) < 0:
        raise Deferred("waiting for CPU, RAM or disk capacity")
    store.heartbeat(host, session, snapshot)
    spec = json.loads((job / "job.json").read_text())
    store.enqueue(project, task, command=["training18", spec["commit"]], resources=RESOURCE,
                  max_attempts=1, evidence={"revision": spec["commit"]})
    existing = [item for item in store.pending(host, session) if item["id"] == task and item["project"] == project]
    lease = existing[0]["lease"] if existing else None
    if not lease:
        if store.pending(host, session):
            raise Deferred("another training job holds the worker lease")
        claim = store.claim(host, session, project=project, task=task)
        if not claim or (claim["project"], claim["task"]) != (project, task):
            raise Deferred("worker capacity unavailable")
        lease = claim["lease"]
    training.atomic_json(job / "lease.json", {"host": host, "session": session, "lease": lease})
    if alias:
        outcome = remote18.submit(alias, job, RESOURCE)
        if not outcome["accepted"]:
            store.report(project, task, host, session, lease, "failed", result=outcome)
            raise ValueError(outcome.get("reason", "remote training not accepted"))
        return
    subprocess.run(["tmux", "new-session", "-d", "-s", "duo18-" + task,
                    sys.executable, str(Path(training.__file__).resolve()), str(job)],
                   check=True, capture_output=True, timeout=10)


def watch(row, payload):
    job = job_path(row["project"], row["id"])
    receipt_path = job / "receipt.json"
    if not receipt_path.exists() and payload.get("ssh_alias"):
        try:
            remote18.collect(payload["ssh_alias"], job, row["id"])
        except ValueError as error:
            if time.time() >= row["expires"]:
                raise ValueError("SSH result unavailable after deadline; retain lease for reconciliation") from error
    if not receipt_path.exists():
        if time.time() < row["expires"]:
            return None
        raise ValueError("training outcome unknown; retain the lease for operator reconciliation")
    receipt = json.loads(receipt_path.read_text())
    lease = json.loads((job / "lease.json").read_text())
    result = receipt.get("result")
    artifact = worker17.checkpoint(job, "receipt.json")
    store.report(row["project"], row["id"], **lease, status="completed" if result else "failed",
                 checkpoint=artifact, result=result)
    return receipt | {"artifact": artifact}


def tick(project, *, available=None, execute=invoke):
    with store.transaction() as db:
        orch.init(db)
        db.execute(TABLE)
        if not store.managed(db, project, time.time()):
            raise ValueError("project is outside the research execution scope")
        policy = json.loads(db.execute("SELECT config FROM orch_projects WHERE id=?", (project,)).fetchone()[0])["director18"]
        row = db.execute("SELECT * FROM director18 WHERE project=? ORDER BY round DESC LIMIT 1", (project,)).fetchone()
        if not row or row["phase"] in TERMINAL | {"WAIT_APPROVAL"}:
            return row["phase"] if row else "IDLE"
        phase = row["phase"]
        payload = json.loads(row["payload"])
        if phase == "DECIDE":
            baseline = db.execute("SELECT payload FROM director18 WHERE project=? AND round=0", (project,)).fetchone()
            base = json.loads(baseline[0]).get("result")
            candidate = payload.get("result")
            prior = db.execute("SELECT payload FROM director18 WHERE project=? AND phase='COMPLETED'", (project,)).fetchall()
            accepted = [json.loads(item[0]).get("result") for item in prior if json.loads(item[0]).get("promotion") == "promoted"]
            reference = min([item for item in [base, *accepted] if item], key=lambda item: item["metrics"]["mean_mse"], default=None)
            promotion = "reference" if row["round"] == 0 else "retained as evidence"
            if reference and candidate and (payload.get("review") or {}).get("verdict") == "promote":
                threshold = policy["min_improvement"]
                after, before = candidate["metrics"], reference["metrics"]
                if (after["mean_mse"] < before["mean_mse"] * (1 - threshold)
                        and sum(new["mse"] < old["mse"] for new, old in zip(after["paired"], before["paired"])) >= 3):
                    promotion = "promoted"
            update(db, row, "COMPLETED", promotion=promotion)
            decision = plan(db, row, payload, policy)
            store.event(db, "decide", {"decision": decision, "promotion": promotion}, project, row["id"])
            return decision
        if row["claim"] and row["expires"] > time.time():
            return "BUSY"
        if row["claim"] and phase == "LAUNCH":
            job = job_path(project, row["id"])
            if (job / "lease.json").exists() and (payload.get("ssh_alias") or (job / "started").exists()
                                                  or (job / "receipt.json").exists()):
                update(db, row, "WATCH", watch_deadline=time.time() + 60)
                return "WATCH"
        if row["claim"] and phase in {"ENGINEER", "REVIEW", "LAUNCH"}:
            update(db, row, "BLOCKED", failure="previous execution outcome unknown; inspect the scratch artifacts")
            return "BLOCKED"
        claim = uuid.uuid4().hex
        duration = 180 if phase in {"ENGINEER", "REVIEW"} else 60
        db.execute("UPDATE director18 SET claim=?,expires=? WHERE project=? AND id=?",
                   (claim, time.time() + duration, project, row["id"]))
    try:
        if phase in {"ENGINEER", "REVIEW"}:
            if payload.get("retry_at", 0) > time.time():
                with store.transaction() as db:
                    db.execute("UPDATE director18 SET claim=NULL,expires=NULL WHERE project=? AND id=? AND claim=?",
                               (project, row["id"], claim))
                return "QUOTA_BACKOFF"
            if available is None:
                quota = orch.quota_status()
                available = {agent: shutil.which(agent) and not quota["all_exhausted"]
                             and quota["available"].get(provider) is not False
                             and (agent != "codex" or not studio.paused())
                             for agent, provider in dispatch17.AGENTS.items()}
            outcome = execute(payload, role=phase, available=available)
            if outcome is None:
                next_phase, details = phase, {"waiting": "eligible model or independent reviewer unavailable"}
            elif outcome["result"] is None and outcome["reason"] in {"quota exhausted", "agent busy"}:
                next_phase, details = phase, {"waiting": outcome["reason"], "failed_agent": outcome["agent"],
                                               "retry_at": time.time() + 60}
            elif outcome["result"] is None:
                attempts = payload.get("agent_failures", 0) + 1
                next_phase = phase if attempts < 2 else "BLOCKED"
                details = {"agent_failures": attempts, "waiting": outcome["reason"], "failed_agent": outcome["agent"],
                           "failed_phase": phase, "last_agent_exit": outcome["exit_code"] if "exit_code" in outcome else None}
            elif phase == "ENGINEER":
                next_phase, details = "STAGE", outcome["result"] | {"engineer": {key: outcome[key] for key in ("agent", "session", "exit_code")}, "waiting": ""}
            else:
                next_phase, details = "DECIDE", {"review": outcome["result"], "reviewer": {key: outcome.get(key) for key in ("agent", "session", "exit_code", "provider_diverse")}, "waiting": ""}
        elif phase == "STAGE":
            next_phase, details = "LAUNCH", stage(row, payload)
        elif phase == "LAUNCH":
            launch(row, payload)
            next_phase, details = "WATCH", {"watch_deadline": time.time() + 90}
        elif phase == "WATCH":
            receipt = watch(dict(row) | {"expires": payload["watch_deadline"]}, payload)
            if receipt:
                next_phase = "DECIDE" if row["round"] == 0 or not receipt.get("result") else "REVIEW"
                details = receipt
            else:
                next_phase, details = phase, {}
        else:
            raise ValueError("unknown director phase")
    except Deferred as error:
        next_phase, details = phase, {"waiting": str(error)}
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as error:
        next_phase, details = "BLOCKED", {"failure": str(error)[:300]}
    with store.transaction() as db:
        current = db.execute("SELECT * FROM director18 WHERE project=? AND id=? AND claim=?",
                             (project, row["id"], claim)).fetchone()
        if current:
            update(db, current, next_phase, **details)
    return next_phase


def tick_all():
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='director18'").fetchone():
            return {}
        projects = [row["project"] for row in db.execute(
            """SELECT d.project FROM director18 d JOIN orch_projects p ON p.id=d.project
               WHERE d.round=(SELECT max(i.round) FROM director18 i WHERE i.project=d.project)
                 AND p.mode='managed' AND p.owner='duo'
                 AND d.phase NOT IN ('COMPLETED','BLOCKED','STOPPED','WAIT_APPROVAL')""")]
    return {project: tick(project) for project in projects}


def resume_review(project, task):
    """Give a valid saved experiment one bounded review restart after adapter repair."""
    with store.transaction() as db:
        row = db.execute("SELECT * FROM director18 WHERE project=? AND id=?", (project, task)).fetchone()
        if not row or row["phase"] != "BLOCKED" or not store.managed(db, project, time.time()):
            raise ValueError("review recovery requires a blocked managed experiment")
        payload = json.loads(row["payload"])
        if (not payload.get("result") or payload.get("waiting") != "invalid structured response"
                or payload.get("review_restarted")):
            raise ValueError("review recovery requires an unreviewed saved result and an unused repair retry")
        update(db, row, "REVIEW", review_restarted=True, prior_agent_failures=payload["agent_failures"],
               agent_failures=0, waiting="", retry_at=0)
    return {"review_resumed": task}



def recover(project, task):
    """Collect a completed training receipt after a lost controller. Never resubmit."""
    with store.transaction() as db:
        row = db.execute("SELECT * FROM director18 WHERE project=? AND id=?", (project, task)).fetchone()
        if not row or row["phase"] != "BLOCKED" or not store.managed(db, project, time.time()):
            raise ValueError("recovery requires a blocked managed experiment")
        payload = json.loads(row["payload"])
        if payload.get("failed_phase") in {"ENGINEER", "REVIEW"}:
            raise ValueError("this recovery handles training receipts only")
    job = job_path(project, task)
    lease_file = job / "lease.json"
    if not lease_file.is_file():
        raise ValueError("no persisted worker lease")
    alias = payload.get("ssh_alias")
    if alias and not (job / "receipt.json").is_file():
        remote18.collect(alias, job, task)
    receipt_file = job / "receipt.json"
    if not receipt_file.is_file():
        raise ValueError("no completed training receipt; keep the existing lease")
    receipt = json.loads(receipt_file.read_text())
    spec = json.loads((job / "job.json").read_text())
    if (receipt.get("result") or {}).get("commit") != spec["commit"]:
        raise ValueError("successful receipt must match the staged revision")
    lease = json.loads(lease_file.read_text())
    with store.transaction(write=False) as db:
        node = db.execute("SELECT state,session FROM research17_hosts WHERE id=?", (lease["host"],)).fetchone()
    if node and node["state"] == "RECOVERING":
        lease["session"] = node["session"]
    elif node and node["state"] == "UNEXPECTED_OFFLINE":
        snapshot = remote18.request(alias, {"action": "probe"}) if alias else gpu_free()
        lease["session"] = "recovered-" + uuid.uuid4().hex
        store.heartbeat(lease["host"], lease["session"], snapshot)
    artifact = worker17.checkpoint(job, "receipt.json")
    store.report(project, task, **lease, status="completed", checkpoint=artifact, result=receipt["result"])
    training.atomic_json(job / "lease.json", lease)
    with store.transaction() as db:
        current = db.execute("SELECT * FROM director18 WHERE project=? AND id=? AND phase='BLOCKED'",
                             (project, task)).fetchone()
        if current:
            update(db, current, "REVIEW" if row["round"] else "DECIDE", result=receipt["result"],
                   artifact=artifact, waiting="", failure=None)
    return {"recovered": task, "artifact": artifact}


def dashboard():
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='director18'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            """SELECT project,id,round,phase,
                      json_extract(payload,'$.result.metrics.mean_mse') AS mean_mse,
                      json_extract(payload,'$.waiting') AS waiting,
                      json_extract(payload,'$.failure') AS failure,
                      json_extract(payload,'$.promotion') AS promotion,
                      json_extract(payload,'$.version') AS version,
                      json_extract(payload,'$.engineer.agent') AS engineer,
                      json_extract(payload,'$.reviewer.agent') AS reviewer
               FROM director18 ORDER BY round DESC LIMIT 50"""
        )]


def status(project):
    with store.transaction(write=False) as db:
        rows = db.execute("SELECT round,id,phase,payload FROM director18 WHERE project=? ORDER BY round", (project,))
        return [dict(row) | {"payload": json.loads(row["payload"])} for row in rows]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-state", required=True)
    parser.add_argument("--port", default=18758, type=int)
    parser.add_argument("action", choices=("pilot", "tick", "status", "approve", "recover", "resume-review", "setup"))
    parser.add_argument("project")
    parser.add_argument("--rounds", default=3, type=int)
    parser.add_argument("--mode", default="AUTONOMOUS")
    parser.add_argument("--task")
    parser.add_argument("--ssh-alias")
    args = parser.parse_args()
    studio.configure_development(args.dev_state, args.port)
    if args.action == "pilot":
        result = pilot(args.project, rounds=args.rounds, mode=args.mode, ssh_alias=args.ssh_alias)
    elif args.action == "approve":
        result = approve(args.project, args.task)
    elif args.action == "tick":
        result = tick(args.project)
    elif args.action == "recover":
        result = recover(args.project, args.task)
    elif args.action == "resume-review":
        result = resume_review(args.project, args.task)
    elif args.action == "setup":
        import scheduler15
        result = scheduler15.upsert("research-execution18", "research_execution18", args.project, interval_s=60)
    else:
        result = status(args.project)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
