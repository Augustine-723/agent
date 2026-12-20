"""Unified task ingress for the existing DuoAI dispatcher and skill workflows."""
import argparse
import json
import sys
import time
import uuid

import agent_protocol19 as protocol
import dispatch17
import memory14
import orchestrator16 as orch
import peer181
import research117
import research17 as store
import studio
import skills19
import sync114
import tool_runtime191

MODE = {"MANUAL", "SUPERVISED", "AUTONOMOUS"}


def project(project_id, title, goal, *, mode="AUTONOMOUS", agents=None, long_term=False):
    sync114.topic_id(project_id)
    if project_id.casefold() == store.PROTECTED:
        raise ValueError("project is outside DuoAI execution authority")
    protocol.metadata("structured-analysis", "investigator", goal=goal)
    if (not isinstance(title, str) or not title.strip() or len(title) > 120
            or mode not in MODE or type(long_term) is not bool):
        raise ValueError("invalid project title or approval mode")
    agents = ["codex", "agy"] if agents is None else agents
    if not isinstance(agents, list) or not agents or any(agent not in dispatch17.AGENTS for agent in agents):
        raise ValueError("invalid executor allowlist")
    policy = {"mode": mode, "agents": list(dict.fromkeys(agents)), "max_rounds": 1,
              "max_tasks": 100, "seconds": 150, "retry_limit": 1}
    with store.transaction() as db:
        dispatch17.init(db)
        if db.execute("SELECT 1 FROM orch_projects WHERE id=?", (project_id,)).fetchone():
            raise ValueError("existing project policy is preserved")
        now = time.time()
        db.execute("""INSERT INTO orch_projects(id,name,goal,metric_key,metric_op,target_value,mode,owner,config,created,updated)
                      VALUES(?,?,?,'quality','>=',1,'managed','duo',?,?,?)""",
                   (project_id, title, goal, json.dumps({"runtime19": {"skills": ["structured-analysis"], "long_term": long_term},
                                                          "dispatch17": policy}), now, now))
        store.event(db, "runtime_project", {"mode": mode, "agents": policy["agents"]}, project_id)
    return project_id


def submit(project_id, instruction, *, request_id, role="investigator", priority=50):
    sync114.topic_id(project_id)
    if not isinstance(instruction, str) or not instruction.strip() or len(instruction) > 6000:
        raise ValueError("enter an instruction of at most 6000 characters")
    sync114.topic_id(request_id)
    protocol.limit(priority, minimum=0, maximum=100, field="task priority")
    with store.transaction() as db:
        dispatch17.init(db)
        key = research117.fingerprint(["runtime19", request_id])
        row, policy = dispatch17.scope(db, project_id)
        runtime_policy = json.loads(row["config"]).get("runtime19", {})
        if "structured-analysis" not in runtime_policy.get("skills", ()):
            raise ValueError("project scope does not authorize this skill")
        meta = protocol.metadata("structured-analysis", role, goal=row["goal"])
        existing = db.execute("SELECT task_id,prompt,context FROM dispatch17 WHERE project_id=? AND idempotency_key=?",
                              (project_id, key)).fetchone()
        if existing:
            prior = json.loads(existing["context"])["runtime19"]
            if existing["prompt"] != instruction or prior["role"] != role or prior["priority"] != priority:
                raise ValueError("request identity already used with different instructions or routing")
            return existing["task_id"]
        topic = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='topics114'").fetchone():
            topic = sync114.read(db, project_id)["body"]
        memory = {"project": [], "long_term": []}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='duo_memory14'").fetchone():
            for name, memory_scope in (("project", project_id), ("long_term", "")):
                if name == "long_term" and not runtime_policy.get("long_term"):
                    continue
                memory[name] = [{"key": item["key"], "body": item["body"][:400]}
                                for item in memory14.search_fts(db, memory_scope, instruction, limit=4) if item["body"]]
        meta["priority"] = priority
        meta["cli_restricted191"] = True
        context = {"deadline": time.time() + 1800, "runtime19": meta,
                   "project_notes": [list(item) for item in (topic or {}).get("rows", [])[-3:]],
                   "memory": memory}
        for item in context["project_notes"]:
            item[1] = item[1][:800]
        task = dispatch17.insert(db, project_id, key, instruction, context, 1, priority, policy)
        if not task:
            raise ValueError("project task budget exhausted")
        store.event(db, "runtime_input", {"role": role, "skill": meta["skill"]}, project_id, task)
        return task


def grant_tool(project_id, tool_id):
    """Explicit operator enrollment. Available through the local CLI only."""
    if tool_id not in tool_runtime191.SPECS:
        raise ValueError("unknown tool capability")
    with store.transaction() as db:
        _, _ = dispatch17.scope(db, project_id)
        row = db.execute("SELECT config FROM orch_projects WHERE id=?", (project_id,)).fetchone()
        config = json.loads(row["config"])
        policy = config.get("runtime19", {})
        if "structured-analysis" not in policy.get("skills", ()):
            raise ValueError("Runtime project enrollment required")
        tools = policy.setdefault("tools191", [])
        if tool_id not in tools:
            tools.append(tool_id)
            db.execute("UPDATE orch_projects SET config=? WHERE id=?", (json.dumps(config), project_id))
            store.event(db, "tool_grant", {"tool_id": tool_id}, project_id)
    return tool_id


def submit_tool(project_id, tool_id, arguments, *, request_id):
    sync114.topic_id(project_id)
    sync114.topic_id(request_id)
    timeout = tool_runtime191.validate(tool_id, arguments)
    with store.transaction() as db:
        dispatch17.init(db)
        row, policy = dispatch17.scope(db, project_id)
        tool_runtime191.authorize(db, project_id, tool_id, arguments)
        key = research117.fingerprint(["tool191", request_id])
        requested = {"id": tool_id, "args": arguments}
        existing = db.execute("SELECT task_id,context FROM dispatch17 WHERE project_id=? AND idempotency_key=?",
                              (project_id, key)).fetchone()
        if existing:
            if json.loads(existing["context"]).get("tool191") != requested:
                raise ValueError("tool request identity has a different payload")
            return existing["task_id"]
        context = {"deadline": time.time() + 1800, "tool191": requested,
                   "runtime19": protocol.metadata("structured-analysis", "builder", goal=row["goal"])}
        task = dispatch17.insert(db, project_id, key, "Tool · " + tool_id, context, 1, 50,
                                 dict(policy, seconds=timeout, retry_limit=0))
        if not task:
            raise ValueError("project task budget exhausted")
        store.event(db, "tool_submit", {"tool_id": tool_id}, project_id, task)
        return task


def adopt_completed(project_id, task):
    """Attach the Runtime view to a settled legacy dispatch without copying or rewriting its receipt."""
    with store.transaction() as db:
        dispatch17.init(db)
        info, _ = dispatch17.scope(db, project_id)
        row = db.execute("SELECT state,context FROM dispatch17 WHERE project_id=? AND task_id=?",
                         (project_id, task)).fetchone()
        if not row or row["state"] not in {"COMPLETED", "FAILED", "CANCELLED"}:
            raise ValueError("only settled legacy dispatches can be adopted")
        context = json.loads(row["context"])
        if context.get("peer181"):
            raise ValueError("peer research owns the legacy task")
        if not context.get("runtime19"):
            context["runtime19"] = protocol.metadata("structured-analysis", "investigator", goal=info["goal"])
            context["runtime19"]["adopted191"] = True
            db.execute("UPDATE dispatch17 SET context=? WHERE project_id=? AND task_id=?",
                       (json.dumps(context, allow_nan=False), project_id, task))
            store.event(db, "runtime_adopt", {"state": row["state"]}, project_id, task)
    return task


def configure_runtime_schedule():
    import scheduler15
    return scheduler15.upsert("agent-runtime19", "agent_runtime19", "runtime19", interval_s=60)


def step(project_id=None):
    """Invoke the owning skill driver or advance the canonical queue."""
    flows = [item for item in peer181.dashboard() if item["state"] not in peer181.TERMINAL
             and not item["paused"] and (project_id is None or project_id == item["project"])]
    advanced = {}
    for flow in flows:
        with store.transaction(write=False) as db:
            row = db.execute("SELECT config FROM orch_projects WHERE id=?", (flow["project"],)).fetchone()
        if not row or not json.loads(row["config"]).get("peer181", {}).get("runtime19"):
            continue
        advanced[flow["project"]] = peer181.step(flow["project"])
    if project_id is not None and project_id in advanced:
        return {"skills": advanced}
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            return {"skills": advanced, "dispatch": {}}
        projects = db.execute(
            """SELECT DISTINCT project_id FROM dispatch17
               WHERE state IN ('QUEUED','DISPATCHED','RUNNING') AND json_extract(context,'$.runtime19.skill')='structured-analysis'
                 AND (? IS NULL OR project_id=?) ORDER BY project_id""", (project_id, project_id)).fetchall()
    return {"skills": advanced, "dispatch": {row["project_id"]: dispatch17.tick(project=row["project_id"])
                                               for row in projects}}


def workspace(project_id=None):
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='orch_projects'").fetchone():
            return {"projects": [], "project": None, "tasks": [], "events": [], "roles": protocol.ROLES, "rankings": [], "skills": skills19.catalogue()}
        projects = []
        for row in db.execute("SELECT id,name,goal,mode,owner,config FROM orch_projects ORDER BY updated DESC LIMIT 100"):
            item = dict(row)
            config = json.loads(item.pop("config"))
            policy = config.get("dispatch17", {})
            item.update(skills=config.get("runtime19", {}).get("skills", []) +
                        (["paired-research"] if config.get("peer181", {}).get("runtime19") else []),
                        authorization=policy.get("mode"), tools=config.get("runtime19", {}).get("tools191", []))
            projects.append(item)
        selected = next((item for item in projects if item["id"] == project_id), projects[0] if projects and not project_id else None)
        if project_id and selected is None:
            raise ValueError("unknown project")
        tasks, events = [], []
        if selected and db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            for row in db.execute(
                """SELECT task_id,prompt,state,reason,agent_id,session_id,exit_code,attempts,approval_state,result,
                          json_extract(context,'$.runtime19.role') AS role,json_extract(context,'$.runtime19.skill') AS skill,
                          json_extract(context,'$.tool191.id') AS tool_id,
                          CASE WHEN json_type(context,'$.tool191') IS NOT NULL OR
                                    json_extract(context,'$.runtime19.cli_restricted191')=1 THEN 1 ELSE 0 END AS cancellable
                   FROM dispatch17 WHERE project_id=? ORDER BY rowid DESC LIMIT 40""", (selected["id"],)):
                item = dict(row)
                if item["result"]:
                    item["result"] = json.loads(item["result"])
                tasks.append(item)
            for row in db.execute(
                """SELECT seq,kind,task,at,body FROM research17_events
                   WHERE project=? AND kind IN ('plan','dispatch','watch','runtime_input','peer_state','evaluate','decide')
                   ORDER BY seq DESC LIMIT 30""", (selected["id"],)):
                events.append(dict(row) | {"body": json.loads(row["body"])})
        return {"projects": projects, "project": selected, "tasks": tasks, "events": events,
                "roles": protocol.ROLES, "rankings": skills19.rankings(db, selected["id"]) if selected else [],
                "skills": skills19.catalogue(), "tool_catalogue": tool_runtime191.catalogue()}


def control(project_id, task, operation):
    sync114.topic_id(project_id)
    sync114.topic_id(task)
    with store.transaction() as db:
        dispatch17.scope(db, project_id)
        row = db.execute("SELECT state,approval_state,context FROM dispatch17 WHERE project_id=? AND task_id=?",
                         (project_id, task)).fetchone()
        context = json.loads(row["context"]) if row else {}
        if not row or context.get("runtime19", {}).get("skill") != "structured-analysis":
            raise ValueError("task is not owned by the structured analysis skill")
        state, reason = row["state"], ""
        if operation == "pause" and state == "QUEUED":
            state = "PAUSED"
        elif operation == "resume" and state == "PAUSED":
            state = "QUEUED"
        elif operation == "cancel" and state in {"QUEUED", "PAUSED", "BLOCKED_APPROVAL"}:
            state = "CANCELLED"
        elif operation == "cancel" and state == "RUNNING" and (
                context.get("tool191") or context["runtime19"].get("cli_restricted191")):
            reason = "execution cancellation requested"
        elif operation != "approve":
            raise ValueError("action unavailable for the current task state")
        if operation != "approve":
            db.execute("UPDATE dispatch17 SET state=?,reason=? WHERE project_id=? AND task_id=?",
                       (state, reason, project_id, task))
            store.event(db, "runtime_control", {"action": operation, "state": state}, project_id, task,
                        identity=uuid.uuid4().hex)
            return state
    return dispatch17.approve(project_id, task)


def artifact(project_id, task, path):
    import hashlib
    with store.transaction(write=False) as db:
        dispatch17.scope(db, project_id)
        row = db.execute("SELECT context,state,result,run_token FROM dispatch17 WHERE project_id=? AND task_id=?",
                         (project_id, task)).fetchone()
        if not row or row["state"] != "COMPLETED" or not json.loads(row["context"]).get("tool191"):
            raise ValueError("completed project tool receipt required")
    result = json.loads(row["result"])
    proofs = result.get("artifacts", []) + result["tool_receipt"]["result"].get("evidence", [])
    proof = next((item for item in proofs if item["path"] == path), None)
    if not proof or proof["bytes"] > 16384:
        raise ValueError("artifact is outside the bounded receipt scope")
    root = tool_runtime191.job_root(project_id, task, row["run_token"])
    candidate = root / path
    if not candidate.resolve().is_relative_to(root.resolve()) or candidate.resolve() != candidate:
        raise ValueError("artifact path is invalid")
    with candidate.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) != proof["bytes"] or hashlib.sha256(raw).hexdigest() != proof["sha256"]:
        raise ValueError("artifact receipt verification failed")
    return {"path": path, "sha256": proof["sha256"], "content": raw.decode("utf-8")}


def api(payload):
    action = payload.get("action", "workspace")
    operations = {"workspace": workspace, "project": project, "submit": submit, "control": control, "submit-tool": submit_tool, "artifact": artifact}
    if action not in operations:
        raise ValueError("unsupported Runtime action")
    data = {key: value for key, value in payload.items() if key != "action"}
    try:
        return operations[action](**data)
    except TypeError:
        raise ValueError("invalid Runtime payload fields") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-state", required=True)
    parser.add_argument("--port", type=int, default=18761)
    parser.add_argument("action", choices=("setup", "tick", "workspace", "project", "submit", "control", "submit-tool", "grant-tool", "adopt-completed", "artifact"))
    args = parser.parse_args()
    studio.configure_development(args.dev_state, args.port)
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    local = {"grant-tool": grant_tool, "adopt-completed": adopt_completed}
    if args.action in local:
        print(json.dumps(local[args.action](**data), ensure_ascii=False))
        return
    result = (configure_runtime_schedule() if args.action == "setup" else step(**data) if args.action == "tick"
              else api({"action": args.action, **data}))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
