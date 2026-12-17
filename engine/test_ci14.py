import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import Duo
import agent9
import ci14
import research117
import studio


def binding():
    return dict(topic="ci-test",task="a"*32,job="b"*32,revision="c"*64,
                repo="fixture/repo",head="d"*40,base="e"*40)


def payload(b,checks):
    return dict(number=7,url="https://github.com/"+b["repo"]+"/pull/7",
                headRefOid=b["head"],baseRefOid=b["base"],baseRefName="main",
                state="OPEN",isCrossRepository=False,isDraft=True,
                reviewDecision="REVIEW_REQUIRED",statusCheckRollup=checks)


class CI(unittest.TestCase):
    def test_exact_head_base_and_required_checks(self):
        b=binding()
        happy=payload(b,[dict(name="unit",status="COMPLETED",conclusion="SUCCESS")])
        self.assertEqual(ci14.classify(b,7,"main",["unit"],happy)["status"],"CI_PASS")
        self.assertEqual(ci14.classify(b,7,"main",["lint"],happy)["status"],"PENDING")
        for key,value in [("headRefOid","f"*40),("baseRefOid","f"*40),("isCrossRepository",True),("state","CLOSED")]:
            self.assertEqual(ci14.classify(b,7,"main",["unit"],{**happy,key:value})["status"],"BLOCKED")
        with self.assertRaises(ValueError):
            ci14.require_names([{}])

    def test_query_cli_compatibility_and_cross_check(self):
        b=binding()
        data=payload(b,[dict(name="unit",status="COMPLETED",conclusion="FAILURE")])
        data.pop("baseRefOid")
        rest=dict(number=7,html_url=data["url"],state="open",draft=True,
                  base=dict(ref="main",sha=b["base"],repo={"full_name":b["repo"]}),
                  head=dict(sha=b["head"],repo={"full_name":b["repo"]}))

        def query(info):
            responses=iter([data,info])
            def run(argv,stdout,**kwargs):
                stdout.write(json.dumps(next(responses)).encode())
                return type("Result",(),{"returncode":0})()
            with patch.object(ci14.shutil,"which",return_value="/fixture/gh"),patch.object(ci14.subprocess,"run",side_effect=run) as call:
                result=ci14.query(b,7)
                self.assertNotIn("baseRefOid",call.call_args_list[0].args[0][-1])
                self.assertEqual(call.call_args_list[1].args[0][1:],["api","repos/fixture/repo/pulls/7"])
                return result

        self.assertEqual(ci14.classify(b,7,"main",["unit"],query(rest))["status"],"FAIL")
        self.assertEqual(ci14.classify(b,7,"main",["unit"],query({**rest,"base":{**rest["base"],"sha":"f"*40}}))["status"],"BLOCKED")
        for changed in [
            {**rest,"head":{**rest["head"],"sha":"f"*40}},
            {**rest,"head":{**rest["head"],"repo":{"full_name":"other/repo"}}},
            {**rest,"base":{**rest["base"],"ref":"other"}},
            {**rest,"state":"closed"},
            {**rest,"draft":False},
        ]:
            with self.assertRaises(ValueError):
                query(changed)

    def test_failure_pending_cancel_and_duplicate_not_pass(self):
        b=binding()
        for conclusion,expected in [("FAILURE","FAIL"),("CANCELLED","PENDING"),
                                    ("SKIPPED","PENDING"),("NEUTRAL","PENDING")]:
            data=payload(b,[dict(name="unit",status="COMPLETED",conclusion=conclusion)])
            self.assertEqual(ci14.classify(b,7,"main",["unit"],data)["status"],expected)
        data=payload(b,[dict(context="unit",state="SUCCESS"),dict(name="unit",status="COMPLETED",conclusion="SUCCESS")])
        self.assertEqual(ci14.classify(b,7,"main",["unit"],data)["status"],"BLOCKED")

    def test_refresh_rechecks_after_query_and_expires(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(studio,"ROOT",Path(tmp)):
            b=binding()
            folder=research117.task_dir(studio.ROOT,b["task"])
            folder.mkdir(parents=True)
            with patch.object(ci14,"bound",return_value=b),patch.object(ci14,"query",return_value=payload(b,[dict(context="unit",state="SUCCESS")])):
                report=ci14.refresh(b["topic"],b["task"],7,"main",["unit"])
            self.assertEqual(report["status"],"CI_PASS")
            record=dict(id=b["job"],topic=b["topic"],state="done",task117=b["task"],
                        experiment117={"revision":{"sha256":b["revision"]}})
            self.assertEqual(ci14.snapshot(record)["status"],"CI_PASS")
            with patch.object(time,"time",return_value=report["checked_at"]+301):
                self.assertEqual(ci14.snapshot(record)["status"],"STALE")
            self.assertIsNone(ci14.snapshot({**record,"topic":"other"}))
            with patch.object(ci14,"bound",side_effect=[b,ValueError("moved")]),patch.object(ci14,"query",return_value=payload(b,[dict(context="unit",state="SUCCESS")])):
                self.assertEqual(ci14.refresh(b["topic"],b["task"],7,"main",["unit"])["status"],"BLOCKED")

    def test_repair_claim_is_idempotent_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(studio,"ROOT",Path(tmp)):
            Duo.initialize_runtime()
            parent=agent9.api(dict(action="new",topic="ci-test",goal="original",managed=True,
                                  adaptive=True,workflow="duo-agent",prefer="o"))["id"]
            with studio.db() as c:
                owner=agent9.get(c,parent)
                owner.update(state="done")
                agent9.save(c,owner)
            b={**binding(),"job":parent}
            report={**b,"pr":7,"base_branch":"main","status":"FAIL","failed":["unit"]}
            with patch.object(ci14,"refresh",return_value=report),patch.object(ci14,"bound",return_value=b),patch("workspace11.options",return_value={"delivery_branch":"duo/ci"}),patch.object(research117,"get",return_value={"spec":{"commands":[],"acceptance_criteria":{},"expected_artifacts":[]}}):
                one=ci14.repair("ci-test",b["task"],7,"main",["unit"])["repair"]
                self.assertEqual(ci14.repair("ci-test",b["task"],7,"main",["unit"])["repair"],one)
                with self.assertRaisesRegex(ValueError,"不可改寫"):
                    ci14.repair("ci-test",b["task"],7,"main",["unit"],reproduce=[["python","run.py"]])
            with studio.db() as c:
                first=agent9.get(c,one)
                first.update(state="done")
                agent9.save(c,first)
            args=dict(action="new",topic="ci-test",parent=one,goal="repair next",managed=True,
                      adaptive=True,workflow="duo-agent",prefer="o")
            meta=dict(repo=b["repo"],pr=7,head="f"*40,task=b["task"],revision=b["revision"])
            two=agent9.api(args,ci_repair=meta)["id"]
            with studio.db() as c:
                second=agent9.get(c,two)
                second.update(state="done")
                agent9.save(c,second)
            with self.assertRaisesRegex(ValueError,"兩次"):
                agent9.api({**args,"parent":two},ci_repair={**meta,"head":"1"*40})

    def test_reproduce_contract_is_validated_before_planning_and_registration(self):
        import agent118
        command=["python","-m","unittest","discover","-s","tests"]
        self.assertEqual(ci14.reproduce_commands([command,command]),[command])
        with self.assertRaises(ValueError):
            ci14.reproduce_commands([["sh","-c","echo test"]])
        record={"assistant118":agent118.start(True),"ci_repair":{"reproduce":[command]}}
        plan=dict(action="plan",instructions="修復",verify="測試",target_files=["app.py"],
                  verify_commands=[["python","run.py"]])
        with self.assertRaisesRegex(ValueError,"不可省略"):
            agent118.decision(record,plan,"fixture")
        agent118.decision(record,dict(plan,verify_commands=plan["verify_commands"]+[command]),"fixture")
        self.assertIn(command,record["assistant118"]["plan"]["verify_commands"])

    def test_repair_keeps_original_contract_and_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"tests").mkdir()
            (root/"tests/test_app.py").write_text("original")
            owner={"topic":"ci-test","ci_repair":{"head":"a"*40,"task":"b"*32}}
            spec={"commands":[["python","test_app.py"]],"acceptance_criteria":{"schema":{"required":{"ok":"boolean"}}},
                  "expected_artifacts":["out/result.json"]}
            with patch("workspace11.options",return_value={"delivery_branch":"duo/ci"}),patch("workspace11.mounted",return_value=root),patch("delivery120.checked_head",return_value="a"*40),patch.object(research117,"get",return_value={"topic":"ci-test","spec":spec}),patch("workspace11.collect",return_value=({},{},root)):
                ci14.guard_repair(owner,spec,{"app.py":"x=1"})
                reproduce=["python","-m","unittest","discover","-s","tests"]
                owner["ci_repair"]["reproduce"]=[reproduce]
                with self.assertRaisesRegex(ValueError,"不得降低"):
                    ci14.guard_repair(owner,spec,{"app.py":"x=1"})
                ci14.guard_repair(owner,{**spec,"commands":spec["commands"]+[reproduce]},{"app.py":"x=1"})
                owner["ci_repair"].pop("reproduce")
                with self.assertRaisesRegex(ValueError,"不得降低"):
                    ci14.guard_repair(owner,{**spec,"commands":[]},{"app.py":"x=1"})
                with self.assertRaisesRegex(ValueError,"不可變更"):
                    ci14.guard_repair(owner,spec,{".github/workflows/ci.yml":"fake"})
                with self.assertRaisesRegex(ValueError,"不可變更"):
                    ci14.guard_repair(owner,spec,{"tests/test_app.py":"fake"})
