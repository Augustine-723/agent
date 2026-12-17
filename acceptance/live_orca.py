"""Verify Orca transports an existing Duo task, without any model calls."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
import agent9
import agent118
import controller117
import Duo
import herdr14
import orca14
import research117
import studio
import workspace11
from live_ci import drive


def run(output):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "BLOCKED", "model_calls": 0}
    try:
        import os
        if os.environ.get("DUO_RUNTIME") != "orca":
            raise ValueError("Set DUO_RUNTIME=orca")
        orca14.configuration()
        studio.configure_development(output / "state", 18749)
        Duo.initialize_runtime()
        work = output / "workspace"
        work.mkdir()
        topic = "orca-acceptance"
        workspace11.configure(topic, {"path": str(work)})
        body = "[1,2]"
        commands = [["tool", "file.sha256", "data.json", "out/hash.json"]]
        job = agent9.api(dict(action="new", topic=topic, goal="Verify Orca task transport",
                             managed=True, adaptive=True, workflow="duo-agent", prefer="o"))["id"]
        report["job"] = job
        with studio.db() as c:
            owner = agent9.get(c, job)
        controller117.prepare(owner)
        with studio.db() as c:
            req = controller117.project(c, topic)["items"][0]["requirement_id"]
        agent118.decision(owner, dict(action="plan", instructions="Hash fixture",
            verify="Check SHA256", target_files=["data.json"], verify_commands=commands),
            "prewritten fixture; no model call")
        spec = dict(task_type="data_preparation", hypothesis="Orca executes the task exactly once",
                    requirement_id=req, workspace="topic", execution_backend="auto",
                    commands=commands, prerequisites=[], expected_artifacts=["out/hash.json"],
                    acceptance_criteria={"schema": {"artifact": "out/hash.json", "required": {"sha256": "string"}}},
                    resource_budget={"timeout_s": 30, "device": "cpu"})
        controller117.register(owner, dict(task=spec, changes={"data.json": body},
                                           reason="prewritten fixture"), "o")
        with studio.db() as c:
            agent9.save(c, owner)
        result = drive(job, 220, allow_model=False)
        with studio.db() as c:
            task = research117.get(c, result["task117"])
        folder = research117.task_dir(studio.ROOT, task["id"])
        attempt = folder / "attempt-1"
        receipt = research117.read_json(attempt / "launch.json", {})
        request = research117.read_json(attempt / "request.json", {})
        proof = task.get("validation") or {}
        artifact = folder / "workspace/out/hash.json"
        digest = research117.read_json(artifact, {}).get("sha256")
        report.update(job_state=result["state"], task=task["id"], model_calls=result["calls"],
                      note=task.get("note"), transport=request.get("transport"), launch=receipt)
        checks = dict(done=result["state"] == "done", zero_model_calls=result["calls"] == 0,
                      orca=request.get("transport") == "orca" and receipt.get("transport") == "orca"
                           and receipt.get("exit") == 0 and bool(receipt.get("handle")),
                      evidence=proof.get("valid") is True,
                      sha256=digest == hashlib.sha256(body.encode()).hexdigest(),
                      once=task["attempt"] == 1 and (attempt / "claimed").is_dir()
                           and (attempt / "launch.claim").is_dir(),
                      original_unchanged=not (work / "data.json").exists())
        if checks["once"]:
            # A second dispatch must be a no-op, not another terminal.
            herdr14.start_once(attempt, receipt.get("terminal", ""), [],
                               transport="orca", workspace=request.get("transport_workspace"))
            checks["once"] = receipt == research117.read_json(attempt / "launch.json", {})
        report.update(checks=checks, artifact_sha256=digest)
        if all(checks.values()):
            report["status"] = "PASS"
    except (OSError, ValueError, KeyError) as exc:
        report["note"] = str(exc)[:1000]
    research117.atomic(output / "orca-report.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 1)
