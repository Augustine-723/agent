"""Prepare an isolated real Git/CI acceptance fixture. Never push or merge.

The first commit is an intentionally flawed prewritten fixture, not an AI
result. The remote repair is a separate opt-in using the existing scheduler.
"""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
import agent9
import agent118
import ci14
import controller117
import delivery120
import Duo
import research117
import studio
import workspace11

TOPIC = "ci-acceptance"
BRANCH = "duo/ci-acceptance"
PORT = 18749
GOOD = 'def normalize(value):\n    return value.strip().lower()\n'
BAD = 'def normalize(value):\n    return value.lower()\n'


def drive(job, timeout, *, allow_model):
    deadline = time.monotonic()+timeout
    while time.monotonic()<deadline:
        with studio.db() as c:
            record=agent9.get(c,job)
        if record["state"] in ("done","blocked","error","waiting_user","paused","stopped"):
            return record
        if not allow_model and (record.get("assistant118") or {}).get("stage") not in ("implement","deliver","done"):
            raise ValueError("fixture attempted to enter a model stage")
        # The seeded fixture has already registered its implementation. Never
        # allow failure to fall back to a real model retry.
        if not allow_model and record.get("phase")!="execution117" and (record.get("assistant118") or {}).get("stage")!="deliver":
            raise ValueError("fixture left the local execution phase")
        agent9.tick(job)
        time.sleep(.4)
    return record


def prepare(output,repo,provider,model,timeout):
    if not ci14.REPO.fullmatch(repo) or not repo.split("/")[1].startswith("duo-ci-acceptance-"):
        raise ValueError("use a dedicated new GitHub repo named duo-ci-acceptance-...")
    output=output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    studio.configure_development(output/"state",PORT)
    report=dict(status="BLOCKED",model_calls=0,fixture=True,topic=TOPIC,repo=repo)
    try:
        Duo.initialize_runtime()
        work=output/"repo"
        work.mkdir()
        git=lambda *args:delivery120.git(work,*args)
        git("init","-b","main")
        git("config","user.name","Duo Acceptance")
        git("config","user.email","duo-acceptance@example.test")
        (work/"app.py").write_text(GOOD,encoding="utf-8")
        (work/"run.py").write_text(
            'import json\nfrom pathlib import Path\nfrom app import normalize\n'
            'assert normalize("HELLO") == "hello"\n'
            'Path("out/result.json").write_text(json.dumps({"passed": 1}))\n',encoding="utf-8")
        (work/"tests").mkdir()
        (work/"tests/test_app.py").write_text(
            'import unittest\nfrom app import normalize\n\n'
            'class Normalize(unittest.TestCase):\n'
            '    def test_space(self):\n        self.assertEqual(normalize(" HELLO "), "hello")\n',
            encoding="utf-8")
        (work/".github/workflows").mkdir(parents=True)
        (work/".github/workflows/ci.yml").write_text(
            'name: Duo fixture CI\non: pull_request\npermissions:\n  contents: read\n'
            'jobs:\n  unit:\n    runs-on: ubuntu-latest\n    steps:\n'
            '      - uses: actions/checkout@v4\n'
            '      - run: python3 -m unittest discover -s tests\n',encoding="utf-8")
        (work/".gitignore").write_text("__pycache__/\nout/\n",encoding="utf-8")
        git("add",".")
        git("commit","-m","Independent CI fixture and original tests")
        git("remote","add","origin","https://github.com/"+repo+".git")
        git("switch","-c",BRANCH)
        workspace11.configure(TOPIC,dict(path=str(work),backend="docker",gpu="cpu",
              image="python:3.12-slim",delivery_branch=BRANCH,model_scope=provider))
        options={"om":model} if provider=="o" else {"gm":model}
        job=agent9.api(dict(action="new",topic=TOPIC,goal="Seed known CI failure (fixed fixture, not an AI response)",
                           managed=True,adaptive=True,workflow="duo-agent",prefer=provider,**options))["id"]
        report["job"]=job
        with studio.db() as c:
            owner=agent9.get(c,job)
        controller117.prepare(owner)
        with studio.db() as c:
            req=controller117.project(c,TOPIC)["items"][0]["requirement_id"]
        commands=[["python","run.py"]]
        plan=dict(action="plan",instructions="固定測試候選，僅本機 smoke test",verify="passed 為 1",
                  target_files=["app.py"],verify_commands=commands,task_type="code_change")
        agent118.decision(owner,plan,"prewritten fixture; no AI call")
        spec=dict(task_type="code_change",hypothesis="local smoke test passes",
                  requirement_id=req,workspace="topic",execution_backend="docker",
                  commands=commands,prerequisites=["app.py","run.py"],
                  expected_artifacts=["out/result.json"],
                  acceptance_criteria={"schema":{"artifact":"out/result.json","required":{"passed":"integer"}},
                                       "metric":{"artifact":"out/result.json","key":"passed","op":"==","value":1}},
                  resource_budget={"timeout_s":30,"device":"cpu"})
        controller117.register(owner,dict(task=spec,changes={"app.py":BAD},reason="prewritten faulty fixture"),provider)
        with studio.db() as c:
            agent9.save(c,owner)
        result=drive(job,timeout,allow_model=False)
        report.update(job_state=result["state"],model_calls=result["calls"],task=result.get("task117"),note=result.get("note"))
        if result["state"]=="done" and result["calls"]==0:
            report.update(binding=ci14.bound(TOPIC,result["task117"]),status="READY_FOR_PR",workspace=str(work))
    except (ValueError,OSError,KeyError) as exc:
        report["note"]=str(exc)[:1000]
    research117.atomic(output/"prepare.json",report)
    return report


def resume(output,job,timeout):
    studio.configure_development(output.resolve()/"state",PORT)
    with studio.db() as c:
        owner=agent9.get(c,job)
    if owner.get("topic")!=TOPIC or not owner.get("ci_repair"):
        raise ValueError("only an explicitly queued repair in this fixture is allowed")
    result=drive(job,timeout,allow_model=True)
    report=dict(status=result["state"],job=job,task=result.get("task117"),model_calls=result["calls"],
                note=result.get("note"))
    if result["state"]=="done":
        report["binding"]=ci14.bound(TOPIC,result["task117"])
    research117.atomic(output.resolve()/("repair-"+job+".json"),report)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    first=sub.add_parser("prepare")
    first.add_argument("--repo",required=True)
    first.add_argument("--provider",choices=["o","g"],required=True)
    first.add_argument("--model",required=True)
    second=sub.add_parser("repair")
    second.add_argument("--job",required=True)
    second.add_argument("--live",action="store_true")
    for cmd in (first,second):
        cmd.add_argument("--output",type=Path,required=True)
        cmd.add_argument("--timeout",type=int,default=300)
    a=p.parse_args()
    if not 30<=a.timeout<=1800:
        p.error("timeout must be 30–1800 seconds")
    if a.command=="prepare":
        result=prepare(a.output,a.repo,a.provider,a.model,a.timeout)
    else:
        if not a.live:
            p.error("explicit --live required for repair model calls")
        result=resume(a.output,a.job,a.timeout)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result["status"] in ("READY_FOR_PR","done") else 1


if __name__=="__main__":
    sys.exit(main())
