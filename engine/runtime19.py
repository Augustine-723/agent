"""Unified task ingress for the existing DuoAI dispatcher and skill workflows."""
import argparse
import json
import shutil
import subprocess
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
_MODEL_CACHE = {"at": 0.0, "data": None}


def discover_models(refresh=False):
    """Discover installed CLI model IDs without fabricating availability."""
    now = time.time()
    if not refresh and _MODEL_CACHE["data"] and now - _MODEL_CACHE["at"] < 300:
        return _MODEL_CACHE["data"]
    agy_models = []
    claude_models = []
    agy_exe = shutil.which("agy")
    if agy_exe:
        try:
            proc = subprocess.run([agy_exe, "models"], capture_output=True, text=True, timeout=10)
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    parts = line.split("\t", 1)
                    if len(parts) == 2 and protocol.SAFE_MODEL.fullmatch(parts[0].strip()):
                        mid, label = parts[0].strip(), parts[1].strip()
                        entry = {"id": mid, "label": label, "provider": "claude" if mid.startswith("claude-") else "agy"}
                        (claude_models if entry["provider"] == "claude" else agy_models).append(entry)
        except (OSError, subprocess.SubprocessError):
            pass
    data = {
        "discovered_at": now,
        "providers": {
            "codex": {"installed": bool(shutil.which("codex")), "models": [], "efforts": list(protocol.EFFORTS["codex"]),
                      "discovery_note": "CLI does not expose a model-list subcommand; specify explicit ID or leave Auto."},
            "agy": {"installed": bool(agy_exe), "models": agy_models, "efforts": list(protocol.EFFORTS["agy"])},
            "claude": {"installed": bool(agy_exe), "models": claude_models, "efforts": list(protocol.EFFORTS["claude"])},
        },
        "execution_modes": list(protocol.EXECUTION_MODES),
    }
    _MODEL_CACHE.update(at=now, data=data)
    return data


def configure_models(project_id, *, agents=None, default_agent=None, default_model=None,
                     default_effort=None, execution_mode=None, fallback_policy=None):
    sync114.topic_id(project_id)
    with store.transaction() as db:
        dispatch17.init(db)
        row, policy = dispatch17.scope(db, project_id)
        config = json.loads(row["config"])
        current_agents = list(policy["agents"])
        if agents is not None:
            if not isinstance(agents, list) or not agents or any(a not in dispatch17.AGENTS for a in agents):
                raise ValueError("at least one supported provider must remain enabled")
            current_agents = list(dict.fromkeys(agents))
            config["dispatch17"]["agents"] = current_agents
        defaults = dict(config.get("runtime19", {}).get("model_defaults") or {})
        sel = protocol.validate_selection(
            agent=default_agent if default_agent is not None else defaults.get("agent"),
            model=default_model if default_model is not None else defaults.get("model"),
            effort=default_effort if default_effort is not None else defaults.get("effort"),
            execution_mode=execution_mode if execution_mode is not None else defaults.get("execution_mode", "adaptive"),
            allowed_agents=current_agents,
        )
        if fallback_policy is not None:
            if fallback_policy not in ("adaptive", "strict"):
                raise ValueError("invalid fallback policy")
            sel["fallback_policy"] = fallback_policy
        elif "fallback_policy" in defaults:
            sel["fallback_policy"] = defaults["fallback_policy"]
        config.setdefault("runtime19", {})["model_defaults"] = sel
        db.execute("UPDATE orch_projects SET config=?,updated=? WHERE id=?",
                   (json.dumps(config, ensure_ascii=False), time.time(), project_id))
        store.event(db, "model_policy", {"agents": current_agents, "defaults": sel}, project_id)
        return {"project_id": project_id, "agents": current_agents, "defaults": sel}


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


def _is_long_horizon_research(instruction: str) -> bool:
    """Detect multi-part read-only research requests that need checkpointed multi-step budget."""
    txt = str(instruction or "").strip()
    if len(txt) >= 180 and "\n" in txt:
        return True
    low = txt.lower()
    markers = ("幫我研究", "深入研究", "假說", "實驗證據", "架構及過往", "research", "investigate", "hypothesis", "multi-agent", "長期記憶")
    return sum(1 for m in markers if m in low) >= 2


def submit(project_id, instruction, *, request_id, role="investigator", priority=50,
           agent=None, model=None, effort=None, execution_mode=None,
           system_inspection=False, allow_readonly_tools=False, conversation_id=None):
    import execution_policy
    inspection_scope = None
    if system_inspection:
        inspection_scope = execution_policy.system_inspection_scope("RESEARCH", allow_readonly_tools)
        if project_id not in (None, ""):
            raise ValueError("system inspection scope must be projectless")
        project_id = "system-inspection"
    sync114.topic_id(project_id)
    if not isinstance(instruction, str) or not instruction.strip() or len(instruction) > 6000:
        raise ValueError("enter an instruction of at most 6000 characters")
    sync114.topic_id(request_id)
    protocol.limit(priority, minimum=0, maximum=100, field="task priority")
    with store.transaction() as db:
        dispatch17.init(db)
        key = research117.fingerprint(["runtime19", request_id])
        if inspection_scope:
            row = {"goal": "Authorized read-only system inspection", "config": json.dumps({})}
            long_horizon = _is_long_horizon_research(instruction)
            policy = {
                "mode": "AUTONOMOUS",
                "agents": ["codex", "agy"],
                "max_rounds": 1,
                "max_tasks": 100,
                "seconds": 300 if long_horizon else 150,
                "retry_limit": 2 if long_horizon else 1,
            }
            if long_horizon and priority == 50:
                priority = 80
            runtime_policy = {"skills": ["structured-analysis"], "long_horizon_research": long_horizon}
        else:
            row, policy = dispatch17.scope(db, project_id)
            runtime_policy = json.loads(row["config"]).get("runtime19", {})
            if "structured-analysis" not in runtime_policy.get("skills", ()):
                raise ValueError("project scope does not authorize this skill")
        defaults = runtime_policy.get("model_defaults") or {}
        sel = protocol.validate_selection(
            agent=agent if agent is not None else defaults.get("agent"),
            model=model if model is not None else defaults.get("model"),
            effort=effort if effort is not None else defaults.get("effort"),
            execution_mode=execution_mode if execution_mode is not None else defaults.get("execution_mode", "adaptive"),
            allowed_agents=policy["agents"],
        )
        meta = protocol.metadata("structured-analysis", role, goal=row["goal"],
                                 requested_agent=sel["agent"], requested_model=sel["model"],
                                 requested_effort=sel["effort"], execution_mode=sel["execution_mode"])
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
        import execution_policy
        auth_policies = tuple(inspection_scope["authorized_policies"] if inspection_scope
                              else runtime_policy.get("authorized_policies") or ("RESEARCH",))
        route = execution_policy.route_instruction(instruction, auth_policies)
        if inspection_scope:
            if route["execution_policy"] != "RESEARCH":
                raise PermissionError("system inspection scope rejects execution escalation")
            # Preserve router decision: never force read-only tools for conversation-only
            # or explicit-denial instructions (e.g. "Do not inspect my server.").
            route["allow_readonly_tools"] = bool(route.get("allow_readonly_tools"))
        resolved_policy = execution_policy.validate_policy(route["execution_policy"], auth_policies)
        conv_history = []
        if conversation_id and db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            for hr in db.execute(
                """SELECT task_id, result FROM dispatch17
                   WHERE state='COMPLETED' AND result IS NOT NULL
                     AND json_extract(context,'$.conversation_id')=?
                   ORDER BY rowid DESC LIMIT 3""", (str(conversation_id)[:80],)
            ).fetchall():
                try:
                    parsed = json.loads(hr["result"])
                    if isinstance(parsed, dict) and parsed.get("finding"):
                        conv_history.append({"task_id": hr["task_id"], "finding": str(parsed["finding"])[:600]})
                except Exception:
                    pass
        context = {"deadline": time.time() + 1800, "runtime19": meta,
                   "execution_policy": resolved_policy,
                   "allow_readonly_tools": route["allow_readonly_tools"],
                   "authorized_policies": list(auth_policies),
                   "conversation_id": str(conversation_id)[:80] if conversation_id else None,
                   "conversation_history": list(reversed(conv_history)),
                   "project_notes": [list(item) for item in (topic or {}).get("rows", [])[-3:]],
                   "memory": memory}
        if resolved_policy in ("EXECUTION", "EVOLUTION"):
            allowed_root = runtime_policy.get("allowed_root") or str(studio.ROOT / "workspaces")
            ws = execution_policy.resolve_workspace(runtime_policy.get("authorized_workspace"), allowed_root)
            context["authorized_workspace"] = str(ws)
            context["allowed_root"] = str(allowed_root)
            meta["cli_restricted191"] = False
        elif (
            system_inspection is True
            and inspection_scope is not None
            and resolved_policy == "RESEARCH"
            and route.get("route") == "runtime"
            and route.get("allow_readonly_tools") is True
        ):
            context["recovery"] = {
                "input_version": "v1",
                "idempotent": True,
                "failure_kind": "disconnect",
                "trusted_source": "runtime19_server_policy",
            }
        for item in context["project_notes"]:
            item[1] = item[1][:800]
        task = dispatch17.insert(db, project_id, key, instruction, context, 1, priority, policy)
        if not task:
            raise ValueError("project task budget exhausted")
        store.event(db, "runtime_input", {"role": role, "skill": meta["skill"], "execution_policy": resolved_policy}, project_id, task)
        return task


_WAKE_LOCK = None
_WAKE_RUNNING = False
_WAKE_PENDING = False


def wake_dispatch(project_id=None):
    """Non-blocking, coalesced immediate wake for the existing runtime19.step() dispatcher."""
    import threading
    global _WAKE_LOCK, _WAKE_RUNNING, _WAKE_PENDING
    if _WAKE_LOCK is None:
        _WAKE_LOCK = threading.Lock()
    with _WAKE_LOCK:
        if _WAKE_RUNNING:
            _WAKE_PENDING = True
            return False
        _WAKE_RUNNING = True
        _WAKE_PENDING = False

    def _run():
        global _WAKE_RUNNING, _WAKE_PENDING
        try:
            while True:
                try:
                    step(project_id)
                except Exception:
                    pass
                with _WAKE_LOCK:
                    if not _WAKE_PENDING:
                        _WAKE_RUNNING = False
                        return
                    _WAKE_PENDING = False
        except BaseException:
            with _WAKE_LOCK:
                _WAKE_RUNNING = False
            raise

    threading.Thread(target=_run, name="duo-event-wake", daemon=True).start()
    return True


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


def revoke_tool(project_id, tool_id):
    """Explicit operator revocation. Available through the local CLI only."""
    with store.transaction() as db:
        _, _ = dispatch17.scope(db, project_id)
        row = db.execute("SELECT config FROM orch_projects WHERE id=?", (project_id,)).fetchone()
        config = json.loads(row["config"])
        policy = config.get("runtime19", {})
        tools = policy.get("tools191", [])
        if tool_id in tools:
            policy["tools191"] = [t for t in tools if t != tool_id]
            db.execute("UPDATE orch_projects SET config=?,updated=? WHERE id=?",
                       (json.dumps(config), time.time(), project_id))
            store.event(db, "tool_revoke", {"tool_id": tool_id}, project_id)
            return True
    return False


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
    with store.transaction(write=False) as db:
        projects = peer181.runnable_projects(db, project_id, runtime_only=True)
    advanced = {project: peer181.step(project) for project in projects}
    if project_id is not None and project_id in advanced:
        return {"skills": advanced}
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            return {"skills": advanced, "dispatch": {}}
    # Deterministic maintenance ALWAYS runs for all projects regardless of skill tag or quota.
    reaped = dispatch17.reap_expired_leases()
    with store.transaction(write=False) as db:
        projects = db.execute(
            """SELECT DISTINCT project_id FROM dispatch17
               WHERE state IN ('QUEUED','DISPATCHED','RUNNING') AND json_extract(context,'$.runtime19.skill')='structured-analysis'
                 AND (? IS NULL OR project_id=?) ORDER BY project_id""", (project_id, project_id)).fetchall()
    return {"skills": advanced, "reaped_expired": reaped,
            "dispatch": {row["project_id"]: dispatch17.tick(project=row["project_id"])
                         for row in projects},
            "replayed_deliveries": dispatch17.replay_pending_deliveries()}


def workspace(project_id=None, *, after_seq=None, limit=40):
    with store.transaction(write=False) as db:
        has_projects = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='orch_projects'").fetchone())
        if not has_projects and project_id != "system-inspection":
            return {"projects": [], "project": None, "tasks": [], "events": [], "roles": protocol.ROLES, "rankings": [], "skills": skills19.catalogue()}
        projects = []
        if has_projects:
            for row in db.execute("SELECT id,name,goal,mode,owner,config FROM orch_projects ORDER BY updated DESC LIMIT 100"):
                item = dict(row)
                config = json.loads(item.pop("config"))
                policy = config.get("dispatch17", {})
                item.update(skills=config.get("runtime19", {}).get("skills", []) +
                            (["paired-research"] if config.get("peer181", {}).get("runtime19") else []),
                            authorization=policy.get("mode"), tools=config.get("runtime19", {}).get("tools191", []),
                            enabled_agents=policy.get("agents", []),
                            model_defaults=config.get("runtime19", {}).get("model_defaults") or {})
                projects.append(item)
        if project_id == "system-inspection":
            selected = {"id": "system-inspection", "name": "System Inspection", "goal": "Authorized read-only system inspection",
                        "mode": "managed", "owner": "duo", "skills": ["structured-analysis"], "authorization": "AUTONOMOUS",
                        "tools": [], "enabled_agents": ["codex", "agy"], "model_defaults": {}}
        else:
            selected = next((item for item in projects if item["id"] == project_id), projects[0] if projects and not project_id else None)
            if project_id and selected is None:
                raise ValueError("unknown project")
        tasks, events = [], []
        if selected and db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            lim = max(1, min(int(limit), 200))
            if after_seq is not None:
                task_sql = """SELECT rowid AS task_seq,task_id,prompt,state,reason,agent_id,session_id,exit_code,attempts,approval_state,result,
                          expected_artifacts,
                          json_extract(context,'$.runtime19.role') AS role,json_extract(context,'$.runtime19.skill') AS skill,
                          json_extract(context,'$.runtime19.requested_agent') AS requested_agent,
                          json_extract(context,'$.runtime19.requested_model') AS requested_model,
                          json_extract(context,'$.runtime19.requested_effort') AS requested_effort,
                          json_extract(context,'$.runtime19.execution_mode') AS execution_mode,
                          json_extract(context,'$.conversation_id') AS conversation_id,
                          json_extract(context,'$.tool191.id') AS tool_id,
                          CASE WHEN json_type(context,'$.tool191') IS NOT NULL OR
                                    json_extract(context,'$.runtime19.cli_restricted191')=1 THEN 1 ELSE 0 END AS cancellable
                   FROM dispatch17 WHERE project_id=? AND rowid>? ORDER BY rowid ASC LIMIT ?"""
                task_params = (selected["id"], int(after_seq), lim)
            else:
                task_sql = """SELECT rowid AS task_seq,task_id,prompt,state,reason,agent_id,session_id,exit_code,attempts,approval_state,result,
                          expected_artifacts,
                          json_extract(context,'$.runtime19.role') AS role,json_extract(context,'$.runtime19.skill') AS skill,
                          json_extract(context,'$.runtime19.requested_agent') AS requested_agent,
                          json_extract(context,'$.runtime19.requested_model') AS requested_model,
                          json_extract(context,'$.runtime19.requested_effort') AS requested_effort,
                          json_extract(context,'$.runtime19.execution_mode') AS execution_mode,
                          json_extract(context,'$.conversation_id') AS conversation_id,
                          json_extract(context,'$.tool191.id') AS tool_id,
                          CASE WHEN json_type(context,'$.tool191') IS NOT NULL OR
                                    json_extract(context,'$.runtime19.cli_restricted191')=1 THEN 1 ELSE 0 END AS cancellable
                   FROM dispatch17 WHERE project_id=? ORDER BY rowid DESC LIMIT ?"""
                task_params = (selected["id"], lim)
            for row in db.execute(task_sql, task_params):
                item = dict(row)
                if item["result"]:
                    item["result"] = json.loads(item["result"])
                tasks.append(item)
            for row in db.execute(
                """SELECT seq,kind,task,at,body FROM research17_events
                   WHERE project=? AND kind IN ('plan','dispatch','watch','runtime_input','peer_state','evaluate','decide')
                   ORDER BY seq DESC LIMIT 30""", (selected["id"],)):
                events.append(dict(row) | {"body": json.loads(row["body"])})
        quota = None
        try:
            q = orch.quota_status()
            quota = {"available": q.get("available"), "all_exhausted": q.get("all_exhausted"),
                     "recommended": q.get("recommended"), "pause_resets": q.get("pause_resets"),
                     "cached": bool(q.get("cached")), "cached_at": q.get("cached_at")}
        except Exception:
            quota = {"available": None, "all_exhausted": None, "note": "quota snapshot unavailable"}
        return {"projects": projects, "project": selected, "tasks": tasks, "events": events,
                "roles": protocol.ROLES, "rankings": skills19.rankings(db, selected["id"]) if selected else [],
                "skills": skills19.catalogue(), "tool_catalogue": tool_runtime191.catalogue(),
                "model_control": {"catalogue": discover_models(), "quota": quota,
                                  "execution_modes": list(protocol.EXECUTION_MODES),
                                  "all_efforts": list(protocol.ALL_EFFORTS)}}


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


PREVIEW_LIMIT = 65536
DOWNLOAD_LIMIT = 10 * 1024 * 1024
TEXT_EXTS = {".md", ".txt", ".json", ".csv", ".py", ".ps1", ".sh", ".yaml", ".yml", ".log", ".patch", ".diff", ".toml", ".ini"}
DOWNLOAD_EXTS = TEXT_EXTS | {".zip", ".tar", ".gz", ".pdf", ".png", ".jpg", ".jpeg", ".webp"}


def _deliverables_dir(project_id):
    import re
    sync114.topic_id(project_id)
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", project_id):
        raise ValueError("invalid project identifier")
    root = (studio.ROOT / "workspaces" / project_id / "artifacts").resolve()
    if not root.is_relative_to(studio.ROOT.resolve()):
        raise ValueError("deliverables path escapes isolated state")
    return root


def _safe_deliverable_name(name):
    import re
    if not isinstance(name, str) or name.startswith(("_", ".")) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}\.[A-Za-z0-9]{1,8}", name):
        return False
    if re.search(r"(^|[._-])(env|secrets?|credentials?|password|passwd|token|apikey|api_key|id_rsa|id_ed25519|pem|pfx|key)($|[._-])", name, re.I):
        return False
    return ("." + name.rsplit(".", 1)[-1].lower()) in DOWNLOAD_EXTS


def _sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _validate_manifest_entry(entry, idx):
    if not isinstance(entry, dict):
        raise RuntimeError(f"artifact manifest entry[{idx}] must be an object")
    for req_key in ("task_id", "name", "relpath", "sha256"):
        val = entry.get(req_key)
        if not isinstance(val, str) or not val.strip():
            raise RuntimeError(f"artifact manifest entry[{idx}] missing required field '{req_key}'")
    ver = entry.get("version")
    if isinstance(ver, bool) or not isinstance(ver, int) or ver < 1:
        raise RuntimeError(f"artifact manifest entry[{idx}] invalid version: {ver!r}")


def _find_publishing_markers(dst_dir, *, filter_task_id=None):
    """Return sorted list of unresolved `.publishing` marker Paths under `_tasks/` (excluding `_abandoned/`)."""
    tasks_dir = dst_dir / "_tasks"
    if not tasks_dir.is_dir():
        return []
    root = tasks_dir / str(filter_task_id) if filter_task_id is not None else tasks_dir
    if not root.is_dir():
        return []
    markers = []
    for p in root.rglob("*.publishing"):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(tasks_dir).parts
        if len(rel_parts) >= 2 and rel_parts[1] == "_abandoned":
            continue
        markers.append(p)
    return sorted(markers)


def _scan_task_artifact_files(dst_dir, *, filter_task_id=None):
    """Return set of relative paths of real files under `_tasks/` (optionally scoped to one task)."""
    tasks_dir = dst_dir / "_tasks"
    if not tasks_dir.is_dir():
        return set()
    root = tasks_dir / str(filter_task_id) if filter_task_id is not None else tasks_dir
    if not root.is_dir():
        return set()
    found = set()
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(tasks_dir).parts
        if len(rel_parts) >= 2 and rel_parts[1] == "_abandoned":
            continue
        if p.name.endswith(".tmp") or p.name.endswith(".publishing"):
            continue
        found.add(str(p.relative_to(dst_dir)))
    return found


def _resolve_stale_publishing_markers(dst_dir, manifest, tid, *, name=None):
    """Under exclusive `_manifest.lock`, resolve stale `.publishing` markers for `tid`.

    When `name` is provided, ONLY markers matching that exact filename are resolved
    so publishing `notes.md` never clears an unresolved marker for `report.md`.
    """
    import os
    manifest_rels = {
        str(e["relpath"])
        for e in manifest
        if isinstance(e, dict) and isinstance(e.get("relpath"), str) and e.get("relpath").strip()
    }
    task_root = dst_dir / "_tasks" / str(tid)
    for marker in _find_publishing_markers(dst_dir, filter_task_id=tid):
        artifact_name = marker.name[: -len(".publishing")]
        if name is not None and artifact_name != str(name):
            continue
        artifact_path = marker.with_name(artifact_name)
        rel_artifact = str(artifact_path.relative_to(dst_dir))
        if rel_artifact in manifest_rels:
            try:
                marker.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        parent_rel = artifact_path.parent.relative_to(task_root).as_posix().replace("/", "_")
        abandoned_dir = task_root / "_abandoned" / f"{parent_rel}_{time.time_ns()}"
        abandoned_dir.mkdir(parents=True, exist_ok=True)
        if artifact_path.exists() or artifact_path.is_symlink():
            os.replace(artifact_path, abandoned_dir / artifact_path.name)
        os.replace(marker, abandoned_dir / marker.name)


def _max_on_disk_version(dst_dir, tid, name):
    """Return highest integer version folder containing `name` under `_tasks/<tid>/v*` or `_abandoned/v*_*`."""
    import re
    tdir = dst_dir / "_tasks" / str(tid)
    if not tdir.is_dir():
        return 0
    best = 0
    for child in tdir.iterdir():
        m = re.fullmatch(r"v(\d+)", child.name)
        if m and child.is_dir() and (child / name).exists():
            best = max(best, int(m.group(1)))
    abandoned = tdir / "_abandoned"
    if abandoned.is_dir():
        for child in abandoned.iterdir():
            m = re.match(r"v(\d+)_", child.name)
            if m and child.is_dir() and (child / name).exists():
                best = max(best, int(m.group(1)))
    return best


def _load_artifact_manifest(dst_dir, *, filter_task_id=None, check_disk_consistency=True, allow_missing_manifest=False):
    if check_disk_consistency or not allow_missing_manifest:
        if _find_publishing_markers(dst_dir, filter_task_id=filter_task_id):
            raise RuntimeError("artifact publication in progress or interrupted")
    mp = dst_dir / "_manifest.json"
    if not mp.is_file():
        if not allow_missing_manifest:
            orphans = _scan_task_artifact_files(dst_dir, filter_task_id=filter_task_id)
            if orphans:
                raise RuntimeError("artifact manifest missing while task-bound artifacts exist")
        return []
    try:
        raw = mp.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as exc:
        raise RuntimeError(f"artifact manifest unreadable or corrupted: {type(exc).__name__}: {exc}") from exc
    if not isinstance(data, list):
        raise RuntimeError(f"artifact manifest invalid root type: {type(data).__name__}")

    valid = []
    manifest_rels = set()
    for idx, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise RuntimeError(f"artifact manifest entry[{idx}] must be an object")
        etid = entry.get("task_id")
        if not isinstance(etid, str) or not etid.strip():
            raise RuntimeError(f"artifact manifest entry[{idx}] missing required field 'task_id'")
        if filter_task_id is not None and etid != str(filter_task_id):
            continue
        _validate_manifest_entry(entry, idx)
        manifest_rels.add(str(entry["relpath"]))
        valid.append(entry)

    if check_disk_consistency:
        on_disk = _scan_task_artifact_files(dst_dir, filter_task_id=filter_task_id)
        unlisted = on_disk - manifest_rels
        if unlisted:
            raise RuntimeError(
                f"artifact manifest inconsistent with disk: {len(unlisted)} unlisted task artifact(s) (possible rollback or empty manifest)"
            )
    return valid


def _save_artifact_manifest(dst_dir, entries):
    import os
    mp = dst_dir / "_manifest.json"
    tmp = dst_dir / f"_manifest.{os.getpid()}.{time.time_ns()}.tmp"
    tmp.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, mp)


def register_deliverable(project_id, src_path, *, task_id=None, version=None, idempotent=False):
    """Safely copy an authorized artifact into project deliverables and return its SHA-256 manifest.

    When `task_id` is provided, stores immutably under `_tasks/<task_id>/v<version>/<name>`
    and records ownership in `_manifest.json` so two tasks registering the same filename
    (e.g. `report.md`) NEVER overwrite each other.
    """
    import re, shutil, urllib.parse
    from pathlib import Path
    with store.transaction(write=False) as db:
        dispatch17.scope(db, project_id)
    src = Path(src_path)
    if src.is_symlink() or not src.is_file():
        raise ValueError("source artifact missing or symlink forbidden")
    if not _safe_deliverable_name(src.name):
        raise ValueError("artifact filename rejected by safety policy")
    size = src.stat().st_size
    if size > DOWNLOAD_LIMIT:
        raise ValueError("artifact exceeds download limit")
    dst_dir = _deliverables_dir(project_id)
    dst_dir.mkdir(parents=True, exist_ok=True)

    if task_id is not None:
        import fcntl
        tid = str(task_id).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", tid):
            raise ValueError("invalid task identifier")
        lock_path = dst_dir / "_manifest.lock"
        with open(lock_path, "a+") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                manifest = _load_artifact_manifest(dst_dir, check_disk_consistency=False, allow_missing_manifest=True)
                _resolve_stale_publishing_markers(dst_dir, manifest, tid, name=src.name)
                if idempotent and version is None:
                    src_sha = _sha256_file(src.resolve())
                    matching = [
                        e for e in manifest
                        if isinstance(e, dict)
                        and e.get("task_id") == tid
                        and e.get("name") == src.name
                        and str(e.get("sha256") or "") == src_sha
                    ]
                    if matching:
                        matching.sort(key=lambda e: int(e.get("version") or 0), reverse=True)
                        for m_entry in matching:
                            rel_m = str(m_entry.get("relpath") or "")
                            if rel_m:
                                cand_m = (dst_dir / rel_m).resolve()
                                if cand_m.is_relative_to(dst_dir) and cand_m.is_file() and _sha256_file(cand_m) == src_sha:
                                    return dict(m_entry)
                existing_versions = [
                    int(e.get("version") or 0)
                    for e in manifest
                    if isinstance(e, dict) and e.get("task_id") == tid and e.get("name") == src.name
                ]
                disk_max = _max_on_disk_version(dst_dir, tid, src.name)
                ver = int(version) if version is not None else (max(max(existing_versions, default=0), disk_max) + 1)
                if ver < 1:
                    raise ValueError("invalid artifact version")
                task_dir = (dst_dir / "_tasks" / tid / f"v{ver}").resolve()
                if not task_dir.is_relative_to(dst_dir):
                    raise ValueError("destination escapes deliverables directory")
                task_dir.mkdir(parents=True, exist_ok=True)
                dst = (task_dir / src.name).resolve()
                if dst.parent != task_dir:
                    raise ValueError("destination escapes task artifact directory")
                if dst.exists():
                    raise ValueError("immutable artifact version already exists")
                marker = task_dir / f"{src.name}.publishing"
                manifest_saved = False
                marker.write_text("", encoding="utf-8")
                try:
                    shutil.copy2(src.resolve(), dst)
                    sha = _sha256_file(dst)
                    rel = str(dst.relative_to(dst_dir))
                    q = urllib.parse.urlencode({"project": project_id, "task": tid, "version": str(ver), "name": src.name, "sha256": sha})
                    entry = {
                        "project_id": project_id,
                        "task_id": tid,
                        "version": ver,
                        "name": src.name,
                        "bytes": dst.stat().st_size,
                        "sha256": sha,
                        "relpath": rel,
                        "download_url": f"/artifact?{q}",
                    }
                    manifest.append(entry)
                    _save_artifact_manifest(dst_dir, manifest)
                    manifest_saved = True
                    return dict(entry)
                except BaseException:
                    if not manifest_saved:
                        try:
                            dst.unlink(missing_ok=True)
                        except OSError:
                            pass
                        if not dst.exists():
                            try:
                                marker.unlink(missing_ok=True)
                            except OSError:
                                pass
                    raise
                finally:
                    if manifest_saved:
                        try:
                            marker.unlink(missing_ok=True)
                        except OSError:
                            pass
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    # Legacy project-scoped flat registration (no provable task_id ownership)
    dst = (dst_dir / src.name).resolve()
    if dst.parent != dst_dir:
        raise ValueError("destination escapes deliverables directory")
    shutil.copy2(src.resolve(), dst)
    sha = _sha256_file(dst)
    q = urllib.parse.urlencode({"project": project_id, "name": dst.name})
    return {"name": dst.name, "task_id": None, "version": None, "bytes": dst.stat().st_size, "sha256": sha, "download_url": f"/artifact?{q}"}


def deliverables(project_id, *, task_id=None):
    """List verified public deliverables for a project (optionally scoped to exact `task_id`)."""
    import urllib.parse
    with store.transaction(write=False) as db:
        dispatch17.scope(db, project_id)
    root = _deliverables_dir(project_id)
    if not root.is_dir():
        return []
    out = []
    manifest = _load_artifact_manifest(root, filter_task_id=task_id, check_disk_consistency=True)
    for e in manifest:
        if not isinstance(e, dict):
            continue
        if task_id is not None and str(e.get("task_id") or "") != str(task_id):
            continue
        name = str(e.get("name") or "")
        rel = str(e.get("relpath") or "")
        if not _safe_deliverable_name(name) or not rel:
            continue
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or p.is_symlink() or not p.is_file():
            # Preserve vanished manifest entries so callers block instead of silently
            # dropping required files or falling back from missing v2 to older v1.
            import os as _os
            out.append({
                "name": name,
                "task_id": e.get("task_id"),
                "version": e.get("version"),
                "bytes": e.get("bytes"),
                "sha256": e.get("sha256"),
                "expected_sha256": e.get("sha256"),
                "missing": True,
                "kind": "text" if _os.path.splitext(name)[1].lower() in TEXT_EXTS else "binary",
                "previewable": False,
                "download_url": e.get("download_url"),
            })
            continue
        size = p.stat().st_size
        if size > DOWNLOAD_LIMIT:
            continue
        ext = p.suffix.lower()
        is_text = ext in TEXT_EXTS
        out.append({
            "name": name,
            "task_id": e.get("task_id"),
            "version": e.get("version"),
            "bytes": size,
            "sha256": _sha256_file(p),
            "expected_sha256": e.get("sha256"),
            "kind": "text" if is_text else "binary",
            "previewable": is_text and size <= PREVIEW_LIMIT,
            "download_url": e.get("download_url"),
        })
    if task_id is None:
        for path in sorted(root.iterdir()):
            if not _safe_deliverable_name(path.name) or path.is_symlink() or not path.is_file():
                continue
            size = path.stat().st_size
            if size > DOWNLOAD_LIMIT:
                continue
            ext = path.suffix.lower()
            is_text = ext in TEXT_EXTS
            q = urllib.parse.urlencode({"project": project_id, "name": path.name})
            out.append({
                "name": path.name,
                "task_id": None,
                "version": None,
                "bytes": size,
                "sha256": _sha256_file(path),
                "kind": "text" if is_text else "binary",
                "previewable": is_text and size <= PREVIEW_LIMIT,
                "download_url": f"/artifact?{q}",
            })
    return out


def open_deliverable(project_id, name, *, task_id=None, version=None, expected_sha256=None):
    """Authorize and return (path, size, sha256, content_type) for bounded streaming download."""
    import mimetypes
    with store.transaction(write=False) as db:
        dispatch17.scope(db, project_id)
    if not _safe_deliverable_name(name):
        raise ValueError("invalid or excluded deliverable filename")
    root = _deliverables_dir(project_id)
    if task_id is not None:
        tid = str(task_id).strip()
        manifest = [
            e for e in _load_artifact_manifest(root, filter_task_id=tid, check_disk_consistency=False)
            if isinstance(e, dict) and e.get("task_id") == tid and e.get("name") == name
            and (version is None or int(e.get("version") or 0) == int(version))
        ]
        if not manifest:
            raise ValueError("task-scoped deliverable not found")
        entry = max(manifest, key=lambda e: int(e.get("version") or 0))
        rel = str(entry.get("relpath") or "")
        candidate = (root / rel).resolve()
        if not candidate.is_relative_to(root) or candidate.is_symlink() or not candidate.is_file():
            raise ValueError("deliverable not found")
        size = candidate.stat().st_size
        if size > DOWNLOAD_LIMIT:
            raise ValueError("deliverable exceeds download limit")
        sha = _sha256_file(candidate)
        if entry.get("sha256") and sha != entry["sha256"]:
            raise ValueError("artifact integrity check failed against manifest")
        if expected_sha256 and sha != expected_sha256:
            raise ValueError("artifact integrity check failed against expected sha256")
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        return candidate, size, sha, ctype
    candidate = root / name
    if candidate.is_symlink() or not candidate.is_file() or candidate.resolve().parent != root:
        raise ValueError("deliverable not found")
    size = candidate.stat().st_size
    if size > DOWNLOAD_LIMIT:
        raise ValueError("deliverable exceeds download limit")
    sha = _sha256_file(candidate)
    if expected_sha256 and sha != expected_sha256:
        raise ValueError("artifact integrity check failed against expected sha256")
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return candidate, size, sha, ctype


def deliverable(project_id, name, *, task_id=None, version=None, expected_sha256=None):
    """Read SHA-256-verified deliverable metadata and bounded text preview."""
    import urllib.parse
    candidate, size, sha, ctype = open_deliverable(
        project_id, name, task_id=task_id, version=version, expected_sha256=expected_sha256
    )
    is_text = candidate.suffix.lower() in TEXT_EXTS
    previewable = is_text and size <= PREVIEW_LIMIT
    content = ""
    if previewable:
        with candidate.open("rb") as stream:
            content = stream.read(PREVIEW_LIMIT).decode("utf-8", errors="replace")
    q_dict = {"project": project_id, "name": name}
    if task_id is not None:
        q_dict["task"] = str(task_id)
    if version is not None:
        q_dict["version"] = str(version)
    q = urllib.parse.urlencode(q_dict)
    return {
        "name": name,
        "task_id": task_id,
        "version": version,
        "bytes": size,
        "sha256": sha,
        "kind": "text" if is_text else "binary",
        "content_type": ctype,
        "previewable": previewable,
        "download_url": f"/artifact?{q}",
        "content": content,
    }


def get_task(project_id, task_id):
    """Direct authorized task lookup by (project_id, task_id), independent of workspace() 40-row window."""
    with store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            return None
        row = db.execute(
            """SELECT rowid AS task_seq,task_id,project_id,prompt,state,reason,agent_id,session_id,
                      exit_code,attempts,retry_limit,approval_state,result,expected_artifacts,
                      json_extract(context,'$.runtime19.role') AS role,
                      json_extract(context,'$.runtime19.skill') AS skill,
                      json_extract(context,'$.conversation_id') AS conversation_id
               FROM dispatch17 WHERE project_id=? AND task_id=?""",
            (project_id, task_id),
        ).fetchone()
        if row is None:
            return None
        item = dict(row)
        if item.get("result"):
            item["result"] = json.loads(item["result"])
        return item


def register_deliverable_bytes(project_id, task_id, name, content_b64):
    """Persist verified deliverable bytes (base64) immutably for a task without overwriting."""
    import base64, tempfile
    from pathlib import Path
    if not _safe_deliverable_name(str(name or "")):
        raise ValueError("artifact filename rejected by safety policy")
    raw = base64.b64decode(str(content_b64 or "").encode("ascii"), validate=True)
    if len(raw) > DOWNLOAD_LIMIT:
        raise ValueError("artifact exceeds download limit")
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / str(name)
        p.write_bytes(raw)
        return register_deliverable(project_id, str(p), task_id=task_id, idempotent=True)


def api(payload):
    action = payload.get("action", "workspace")
    operations = {"workspace": workspace, "get_task": get_task, "project": project, "submit": submit, "control": control,
                  "submit-tool": submit_tool, "artifact": artifact,
                  "deliverables": deliverables, "deliverable": deliverable,
                  "register_deliverable_bytes": register_deliverable_bytes,
                  "configure-models": configure_models, "models": discover_models}
    if action not in operations:
        raise ValueError("unsupported Runtime action")
    data = {key: value for key, value in payload.items() if key != "action"}
    try:
        result = operations[action](**data)
    except TypeError:
        raise ValueError("invalid Runtime payload fields") from None
    if action in ("submit", "submit-tool"):
        wake_dispatch(data.get("project_id") or "system-inspection")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-state", required=True)
    parser.add_argument("--port", type=int, default=18761)
    parser.add_argument("action", choices=("setup", "tick", "workspace", "project", "submit", "control", "submit-tool", "grant-tool", "revoke-tool", "adopt-completed", "artifact"))
    args = parser.parse_args()
    studio.configure_development(args.dev_state, args.port)
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    local = {"grant-tool": grant_tool, "revoke-tool": revoke_tool, "adopt-completed": adopt_completed}
    if args.action in local:
        print(json.dumps(local[args.action](**data), ensure_ascii=False))
        return
    result = (configure_runtime_schedule() if args.action == "setup" else step(**data) if args.action == "tick"
              else api({"action": args.action, **data}))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
