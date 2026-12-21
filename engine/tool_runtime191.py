"""Project-authorized tool envelopes and concrete adapters on the existing task ledger."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

import execution11
import research17 as store
import studio
import tools14
import training18
import worker17

ROOT = Path(__file__).resolve().parent
SPECS = {
    "native.json-summary": ("native", {"value": (list, dict)}, 10),
    "cli.git-version": ("cli", {}, 10),
    "cli.git-inspect": ("cli", {"repo": (str,), "symbols": (list,)}, 60),
    "mcp.memory-status": ("mcp", {}, 15),
    "api.approved-recipe": ("api", {"recipe": (str,)}, 30),
    "script.verify-limiter": ("custom-script", {"candidate_task": (str,)}, 40),
}
HEX_ID = re.compile(r"[a-f0-9]{32}")
CHECKS = """from candidate import Limiter
def invalid(action):
    try:
        action()
    except ValueError:
        return
    raise AssertionError("expected ValueError")
invalid(lambda: Limiter(0, 4))
invalid(lambda: Limiter(2, 0))
limiter = Limiter(2, 5)
assert [limiter.allow(t) for t in (0, 0, 1, 4, 5, 5, 5, 10)] == [True, True, False, False, True, True, False, True]
limit = Limiter(1, 10)
assert limit.allow(3)
assert not limit.allow(7)
invalid(lambda: limit.allow(6))
assert limit.allow(13)
"""


def catalogue():
    schema_types = {str: "string", list: "array", dict: "object"}
    return {key: {"adapter": adapter, "timeout": timeout, "schema": {"type": "object",
            "required": list(fields), "additionalProperties": False, "properties": {
                field: {"type": [schema_types[item] for item in types] if len(types) > 1 else schema_types[types[0]]}
                for field, types in fields.items()}}} for key, (adapter, fields, timeout) in SPECS.items()}


def validate(key, args):
    if key not in SPECS or not isinstance(args, dict):
        raise ValueError("unknown tool or invalid arguments")
    _, fields, timeout = SPECS[key]
    if (set(args) != set(fields) or any(type(args[name]) not in allowed for name, allowed in fields.items())
            or len(json.dumps(args, allow_nan=False)) > 12000):
        raise ValueError("tool schema validation failed")
    if key == "script.verify-limiter" and not HEX_ID.fullmatch(args["candidate_task"]):
        raise ValueError("invalid candidate task ID")
    if key == "cli.git-inspect":
        if not isinstance(args["repo"], str) or not args["repo"].strip():
            raise ValueError("repo path required")
        if not isinstance(args["symbols"], list) or len(args["symbols"]) > 16 or any(not isinstance(s, str) or not s.strip() or len(s) > 64 for s in args["symbols"]):
            raise ValueError("symbols must be up to 16 short strings")
    return timeout


def authorize(db, project, key, args):
    if not store.managed(db, project, time.time()):
        raise ValueError("controller does not own the project")
    row = db.execute("SELECT config FROM orch_projects WHERE id=?", (project,)).fetchone()
    if key not in json.loads(row["config"]).get("runtime19", {}).get("tools191", []):
        raise ValueError("tool has no authorization for this project")
    validate(key, args)
    if key == "cli.git-inspect":
        repo_path = Path(args["repo"]).expanduser().resolve()
        if not str(repo_path).startswith(str(studio.ROOT.resolve())):
            raise ValueError("repo path must stay inside isolated Duo state")


def job_root(project, task, token):
    import hashlib
    if not HEX_ID.fullmatch(task) or not HEX_ID.fullmatch(token):
        raise ValueError("invalid tool receipt identity")
    project_part = hashlib.sha256(project.encode()).hexdigest()[:24]
    root = studio.ROOT / "tools191" / project_part / task / token
    if root.resolve() != root.absolute():
        raise ValueError("tool directory must be inside the isolated state")
    return root


def candidate_for(db, project, task):
    row = db.execute("SELECT result,session_id,agent_id,context FROM dispatch17 WHERE project_id=? AND task_id=? AND state='COMPLETED'",
                     (project, task)).fetchone()
    if (not row or row["agent_id"] != "codex" or not row["session_id"]
            or not json.loads(row["context"]).get("runtime19", {}).get("cli_restricted191")):
        raise ValueError("completed project-local Codex candidate required")
    source = json.loads(row["result"])["next_step"].strip()
    if not source or len(source) > 4000:
        raise ValueError("candidate source exceeds the scoped contract")
    compile(source, "candidate.py", "exec")
    return source + "\n"


def execute(row):
    tool = json.loads(row["context"])["tool191"]
    key, args = tool["id"], tool["args"]
    timeout = min(validate(key, args), row["timeout"])
    try:
        with store.transaction(write=False) as db:
            authorize(db, row["project_id"], key, args)
            source = candidate_for(db, row["project_id"], args["candidate_task"]) if key == "script.verify-limiter" else None
        if source is not None:
            live = worker17.sample(studio.ROOT)
            sessions = subprocess.run(["tmux", "list-sessions", "-F", "#S"], text=True,
                                      capture_output=True, timeout=5).stdout.splitlines()
            if (live["cpu"] < 1 or live["ram_mib"] < 256 or live["disk_mib"] < 128
                    or any(name.startswith("duo18-") for name in sessions)):
                return None, None, "tool resource unavailable", None
        folder = job_root(row["project_id"], row["task_id"], row["run_token"])
        folder.mkdir(parents=True, exist_ok=False)
        config = None
        if key == "api.approved-recipe":
            argv = ["tool", args["recipe"], "out/response.json"]
            config = tools14.resolve_commands(studio.ROOT, row["project_id"], [argv])[args["recipe"]]
            if "recipe" not in config:
                raise ValueError("API tool requires a project-approved HTTPS recipe")
        request = {"tool": key, "args": args, "source": source,
                   "folder": str(folder), "task": row["task_id"], "api_config": config}
    except (ValueError, OSError, SyntaxError, KeyError, subprocess.SubprocessError):
        return None, None, "tool validation or authorization failed", None

    with subprocess.Popen([sys.executable, str(ROOT / "tool_runtime191.py"), "--worker"],
                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          text=True, env={"PATH": "/usr/bin:/bin", "HOME": str(folder)}, start_new_session=True) as process:
        started = time.monotonic()
        data = json.dumps(request)
        while True:
            try:
                process.communicate(data, timeout=0.25)
                with store.transaction(write=False) as db:
                    cancelled = db.execute("SELECT reason FROM dispatch17 WHERE task_id=?", (row["task_id"],)).fetchone()
                if cancelled and cancelled["reason"] == "execution cancellation requested":
                    if key == "script.verify-limiter":
                        execution11.remove_container("duo191-" + row["task_id"])
                    return None, None, "tool cancelled", None
                break
            except subprocess.TimeoutExpired:
                data = None
                with store.transaction(write=False) as db:
                    status = db.execute("SELECT reason FROM dispatch17 WHERE task_id=?", (row["task_id"],)).fetchone()
                if time.monotonic() - started >= timeout or not status or status["reason"] == "execution cancellation requested":
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.communicate()
                    if key == "script.verify-limiter":
                        execution11.remove_container("duo191-" + row["task_id"])
                    return None, None, "tool cancelled" if status and status["reason"] == "execution cancellation requested" else "tool timed out", None
    proof_path = folder / "receipt.json"
    if process.returncode or not proof_path.is_file():
        return None, None, "tool worker failed", process.returncode
    proof = json.loads(proof_path.read_text())
    return {"finding": proof["finding"], "next_step": proof["next_step"],
            "tool_receipt": proof, "artifacts": [worker17.checkpoint(folder, "receipt.json")]}, None, "", 0


async def memory_status(folder):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    args = [str(ROOT / "shared_memory_mcp14.py"), "--vault", str(folder / "vault"), "--project", "isolated-tool"]
    parameters = StdioServerParameters(command=sys.executable, args=args, env={"HOME": str(folder)})
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            available = await session.list_tools()
            if "memory_status" not in {tool.name for tool in available.tools}:
                raise ValueError("approved MCP capability missing")
            answer = await session.call_tool("memory_status", {})
            if answer.isError:
                raise ValueError("MCP returned an error")
            return answer.model_dump(mode="json")


def verify_limiter(folder, source, task):
    repo = folder / "engineering"
    repo.mkdir(mode=0o700)
    (repo / "candidate.py").write_text(source, encoding="utf-8")
    (repo / "verify_candidate.py").write_text(CHECKS, encoding="utf-8")
    image = training18.runtime_image()
    command = execution11.docker_base("duo191-" + task, False, image=image, small=True)
    command[-1:-1] = ["--mount", f"type=bind,source={repo},target=/work,readonly", "--workdir", "/work"]
    subprocess.run(command + ["python", "-B", "verify_candidate.py"], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=30)
    training18.git(repo, "init", "-q")
    training18.git(repo, "add", "candidate.py", "verify_candidate.py")
    training18.git(repo, "commit", "-qm", "Implement and verify bounded sliding-window limiter")
    commit = training18.git(repo, "rev-parse", "HEAD")
    return {"git_commit": commit, "image": image, "suite": "boundary, rejected-request, constructor and monotonic-time checks",
            "evidence": [worker17.checkpoint(folder, "engineering/" + name) for name in
                         ("candidate.py", "verify_candidate.py")]}


def worker(request):
    key, args = request["tool"], request["args"]
    validate(key, args)
    folder = Path(request["folder"])
    if key == "native.json-summary":
        input_path = folder / "input.json"
        input_path.write_text(json.dumps(args["value"]), encoding="utf-8")
        argv = ["tool", "json.summary", "input.json", "out/summary.json"]
        config = tools14.resolve_commands(folder, "", [argv])["json.summary"]
        result = tools14.execute(folder, argv, config)
        result["evidence"] = [worker17.checkpoint(folder, result["output"])]
    elif key == "cli.git-version":
        result = {"version": training18.git(folder, "--version")}
    elif key == "cli.git-inspect":
        repo = Path(args["repo"]).expanduser().resolve()
        commit = training18.git(repo, "rev-parse", "HEAD")
        matches = {}
        for sym in args["symbols"]:
            proc = subprocess.run(["git", "-C", str(repo), "grep", "-n", "-F", sym, "--", "*.py"],
                                  capture_output=True, text=True, timeout=15)
            lines = proc.stdout.splitlines()[:25]
            matches[sym] = lines
        summary_path = folder / "out" / "inspect.json"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(json.dumps({"commit": commit, "repo": str(repo), "matches": matches},
                                           ensure_ascii=False, indent=2), encoding="utf-8")
        result = {"commit": commit, "symbols_checked": len(args["symbols"]),
                  "matched_symbols": sum(1 for v in matches.values() if v),
                  "evidence": [worker17.checkpoint(folder, "out/inspect.json")]}
    elif key == "mcp.memory-status":
        import asyncio
        result = asyncio.run(memory_status(folder))
    elif key == "api.approved-recipe":
        result = tools14.execute(folder, ["tool", args["recipe"], "out/response.json"], request["api_config"])
        result["evidence"] = [worker17.checkpoint(folder, result["output"])]
    else:
        result = verify_limiter(folder, request["source"], request["task"])
    training18.atomic_json(folder / "receipt.json", {"tool_id": key, "adapter": SPECS[key][0],
        "status": "SUCCEEDED", "result": result, "finding": f"{key} completed",
        "next_step": "Inspect the verified structured receipt.", "completed_at": time.time()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", required=True)
    parser.parse_args()
    worker(json.load(sys.stdin))
