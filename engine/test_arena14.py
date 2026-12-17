import sqlite3
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import time

import arena14
import agent9
import accounts
import studio
import Duo


def route(p="o",model="gpt-6.2-sol",effort="medium",stage="implement"):
    return dict(provider=p,model=model,effort=effort,stage=stage)


class ArenaTests(unittest.TestCase):
    def setUp(self):
        self.c=self.enterContext(sqlite3.connect(":memory:"))
        self.o=route()
        self.g=route("g","gemini-4-neon-high",None)

    def event(self,i,r,passed,topic="project",task_type="code_change",risk="standard"):
        task={"id":i,"topic":topic,"arena_route":r,"status":"ACCEPTED" if passed else "FAILED",
              "spec":{"task_type":task_type},"validation":{"valid":passed},"arena_risk":risk}
        return arena14.execution(self.c,task,{"steps":[{"exit":0 if passed else 1}]})

    def test_only_real_validation_and_idempotency(self):
        self.assertTrue(self.event("task1",self.o,True))
        self.assertFalse(self.event("task1",self.o,True))
        self.assertFalse(arena14.execution(self.c,{"id":"empty","arena_route":self.o,"status":"ACCEPTED"},{"steps":[]}))
        self.assertFalse(arena14.execution(self.c,{"id":"blocked","arena_route":self.o,"status":"BLOCKED"},{"steps":[{"exit":1}]}))
        self.assertFalse(arena14.execution(self.c,{"id":"invalid","arena_route":self.o,"status":"ACCEPTED","validation":{"valid":False}},{"steps":[{"exit":0}]}))
        row=arena14.report(self.c,"project")[0]
        self.assertEqual(row["evidence_count"],1)
        self.assertEqual(row["acceptance_rate"],1)
        self.assertEqual(arena14.report(self.c,"different"),[])

    def test_rank_requires_matching_evidence_for_all(self):
        for i in range(5):
            self.event("o"+str(i),self.o,i==0)
            self.event("g"+str(i),self.g,True,task_type="training")
        self.assertEqual(arena14.rank(self.c,"project","implement",[self.o,self.g],task_type="code_change"),[self.o,self.g])
        for i in range(5):
            self.event("gcode"+str(i),self.g,True)
        self.assertEqual(arena14.rank(self.c,"project","implement",[self.o,self.g],task_type="code_change"),[self.g,self.o])
        self.assertEqual(arena14.rank(self.c,"project","plan",[self.o,self.g],task_type="code_change"),[self.o,self.g])
        self.assertEqual(arena14.rank(self.c,"project","implement",[self.o,route("g","",None)],task_type="code_change")[0],self.o)

    def test_durable_evidence_is_not_pooled_with_standard(self):
        routes=[self.o,self.g]
        for i in range(5):
            self.event("s-o"+str(i),self.o,False)
            self.event("s-g"+str(i),self.g,True)
        self.assertEqual(arena14.rank(self.c,"project","implement",routes,task_type="code_change"),routes[::-1])
        self.assertEqual(arena14.rank(self.c,"project","implement",routes,task_type="code_change",risk_profile="durable"),routes)
        for i in range(5):
            self.event("d-o"+str(i),self.o,False,risk="durable")
            if i<4:
                self.event("d-g"+str(i),self.g,True,risk="durable")
        self.assertEqual(arena14.rank(self.c,"project","implement",routes,task_type="code_change",risk_profile="durable"),routes)
        self.event("d-g4",self.g,True,risk="durable")
        self.assertEqual(arena14.rank(self.c,"project","implement",routes,task_type="code_change",risk_profile="durable"),routes[::-1])
        row=next(x for x in arena14.report(self.c,"project") if x["provider"]=="g")
        self.assertEqual(row["risk_task_types"]["durable"]["code_change"],{"accepted":5})
        self.assertEqual(row["task_types"]["code_change"],{"accepted":5})

    def test_plan_validates_profile_and_does_not_downgrade_deep_plan(self):
        import agent118
        record={"assistant118":agent118.start(adaptive=True)}
        plan=dict(action="plan",instructions="保留資料",verify="重啟與並行測試",target_files=["run.py"],
                  verify_commands=[["python","run.py"]],task_type="code_change",
                  risk_profile="durable",independent_review=True)
        with self.assertRaises(ValueError):
            agent118.decision(record,dict(plan,risk_profile="unlimited"),"fixture")
        with self.assertRaises(ValueError):
            agent118.decision(record,{k:v for k,v in plan.items() if k!="task_type"},"fixture")
        agent118.decision(record,plan,"fixture")
        self.assertEqual(record["assistant118"]["stage"],"deep_plan")
        agent118.decision(record,dict(plan,risk_profile="standard"),"fixture")
        self.assertEqual(record["assistant118"]["plan"]["risk_profile"],"durable")
        self.assertEqual(record["assistant118"]["stage"],"implement")

    def test_format_is_not_evidence(self):
        record={"topic":"project","calls":1,"assistant118":{"model_route":self.o},"id":"job"}
        arena14.response(self.c,record,"valid")
        arena14.response(self.c,record,"invalid")
        record["calls"]=2
        arena14.response(self.c,record,"quota")
        row=arena14.report(self.c,"project")[0]
        self.assertEqual(row["format_rate"],1)
        self.assertIsNone(row["acceptance_rate"])
        self.assertEqual(row["responses"]["quota"],1)

    def test_quota_reset_unknown_and_fable_isolated(self):
        snap={"o":{"rows":[{"group":"codex","left":0,"exhausted":True,"reset":time.time()*1000+60000}]},
              "g":{"rows":[{"group":"Gemini Models","bucket":"gemini-5h","left":99,"exhausted":False}]}}
        self.assertFalse(arena14.snapshot_status(snap,"o"))
        self.assertTrue(arena14.snapshot_status(snap,"g"))
        self.assertIsNone(arena14.snapshot_status(snap,"f"))
        snap["o"]["rows"][0]["reset"]=1
        self.assertIsNone(arena14.snapshot_status(snap,"o"))

    def test_matched_benchmark_grade_no_self_rating(self):
        import arena_benchmark14 as bench
        case=bench.CASES[0]
        self.assertEqual(bench.grade(case,'{"unique":3,"total":7}')["matches"],2)
        self.assertEqual(bench.grade(case,'{"unique":3,"total":true}')["matches"],1)
        self.assertFalse(bench.grade(case,"100% correct")["format"])
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        out=root/"results.jsonl"
        with patch("studio.paused",return_value=False),patch("accounts.invoke",side_effect=accounts.Exhausted("quota")) as model:
            bench.run(["o:gpt-6.2-sol:medium","g:gemini-4-neon-high"],out)
            self.assertEqual(model.call_count,2)
        rows=[__import__("json").loads(line) for line in out.read_text().splitlines()]
        self.assertEqual(len(rows),6)
        self.assertEqual(sum(i["status"]=="quota-skipped" for i in rows),4)


class RoutingIntegration(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,"ROOT",root))
        Duo.initialize_runtime()
        self.record=agent9.start({"goal":"fixture","topic":"arena","profile":"standard","mode":"agent","prefer":"o","managed":True})
        self.record["assistant118"]={"stage":"implement","adaptive":True,"role_models":True,"plan":{"task_type":"code_change"}}
        self.record["config"].update(third=False,om="gpt-6.2-sol",gm="gemini-4-neon-high")

    def test_skip_quota_and_no_fable_worker(self):
        snap={"o":{"rows":[{"group":"codex","left":0,"exhausted":True}]},
              "g":{"rows":[{"group":"Gemini","bucket":"gemini-5h","left":50}]}}
        with patch("arena14.enabled",return_value=True),patch("accounts.resolve"),patch("usage.snapshot",return_value=snap),patch("agent9.call_assistant_model",return_value="answer") as call:
            self.assertEqual(agent9.assistant_invoke(self.record,"question","team"),("answer","g"))
            self.assertEqual(call.call_args.args[1],"g")
            self.assertNotIn("f",self.record["assistant118"]["arena_choice"]["eligible"])

    def test_all_quota_pause_manual_resume(self):
        snap={"o":{"rows":[{"group":"codex","left":0,"exhausted":True}]},
              "g":{"rows":[{"group":"Gemini","bucket":"gemini-5h","left":0}]}}
        with patch("arena14.enabled",return_value=True),patch("accounts.resolve"),patch("usage.snapshot",return_value=snap),patch("agent9.call_assistant_model") as call:
            self.record["assistant118"]["feedback"]="checkpoint"
            self.assertEqual(agent9.assistant_invoke(self.record,"question","team"),(None,None))
            call.assert_not_called()
            self.assertEqual(self.record["state"],"paused")

if __name__=="__main__":
    unittest.main()
