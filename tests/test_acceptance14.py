import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'acceptance'))
import live_benchmark as benchmark


class Acceptance(unittest.TestCase):
    def test_timeout_report_exists_before_request_and_names_actual_blocker(self):
        from unittest.mock import patch
        import accounts
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"bench"
            def timeout(*args,**kwargs):
                self.assertEqual(json.loads((out/"report.json").read_text())["status"],"RUNNING")
                raise accounts.ModelTimeout("回覆",300)
            with patch.object(benchmark.studio,"ROOT",Path(tmp)/"original"), \
                 patch.object(benchmark.execution11,"local_docker"), \
                 patch("accounts.invoke",side_effect=timeout), \
                 patch.dict("os.environ",{"DUO_RUNTIME":"local","DUO_NATIVE_EDIT":"0","DUO_MEMORY_ROOT":""}):
                report=benchmark.run(out,"o","gpt-6.2-sol",30)
            self.assertEqual(report["status"],"BLOCKED")
            self.assertEqual(report["block_code"],"model-timeout")
            self.assertEqual(report["model_request"]["status"],"timeout")
            self.assertEqual(report["model_calls"],1)
            self.assertGreater(report["model_request"]["prompt_bytes"],0)

    def test_hidden_cases_distinguish_hardcoded_and_correct_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=Path(tmp)/'result.json'
            cases=benchmark.hidden_cases()
            result.write_text('{"count":2,"unique":1,"total":3}')
            self.assertFalse(any(benchmark.score(result,case) for case in cases))
            for case in cases:
                result.write_text(json.dumps(benchmark.expected(case)))
                self.assertTrue(benchmark.score(result,case))
            result.write_text('{"count":true,"unique":1,"total":3}')
            self.assertFalse(benchmark.score(result,[{'id':'a','value':3}]))

    def test_four_step_oracle_no_duplicate_notice_and_persistent_query(self):
        import live_four_step as four
        state={"slots":[],"snapshots":{},"notices":[]}
        reports=[]
        for slot,rows,query in four.cases():
            state,report=four.oracle(state,slot,rows,query)
            reports.append(report)
        self.assertEqual(state["slots"],["slot-a","slot-b","slot-c","slot-d"])
        self.assertEqual(state["notices"],["slot-a","slot-c","slot-d"])
        self.assertTrue(reports[1]["duplicate"])
        self.assertFalse(reports[2]["changed"])
        self.assertEqual([r["slot"] for r in reports[-1]["matches"]],["slot-a","slot-b","slot-c"])
        self.assertEqual(reports[0]["matches"],reports[1]["matches"])
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"report.json"
            out.write_text(json.dumps(reports[1]))
            self.assertTrue(four.matches(out,reports[1]))
            out.write_text(json.dumps({**reports[1],"duplicate":1}))
            self.assertFalse(four.matches(out,reports[1]))

    def test_four_step_verifier_runs_five_real_fixture_processes(self):
        import live_four_step as four
        from unittest.mock import patch
        # Trusted fixture, not agent output. Only Docker selection is replaced;
        # the supervisor really executes the fixture in five fresh processes.
        program = """
import json,sys
from pathlib import Path
source,slot,query=sys.argv[1:]
p=Path('out/state.json')
s=json.loads(p.read_text()) if p.exists() else dict(slots=[],snapshots={},notices=[])
seen=slot in s['snapshots']
changed=False
if not seen:
    rows=sorted(json.loads(Path(source).read_text()),key=lambda x:x['id'])
    changed=not s['slots'] or s['snapshots'][s['slots'][-1]]!=rows
    s['slots'].append(slot)
    s['snapshots'][slot]=rows
    if changed:s['notices'].append(slot)
p.write_text(json.dumps(s))
result=dict(slot=slot,duplicate=seen,count=len(s['snapshots'][slot]),changed=changed,
    matches=[dict(slot=k,**v) for k in s['slots'] for v in s['snapshots'][k] if v['id']==query])
Path('out/report.json').write_text(json.dumps(result))
"""
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            candidate=root/"run.py"
            candidate.write_text(program)
            folder=root/"checks"
            folder.mkdir()
            env={"backend":"native","python":sys.executable,"gpu":False}
            with patch.object(four.execution11,"choose",return_value=env):
                checks=four.verify(candidate,folder)
                self.assertEqual(len(checks),5)
                self.assertTrue(all(x["matched"] and x["process"]["pid"] for x in checks))
                rejected=root/"rejected"
                rejected.mkdir()
                candidate.write_text("print('PASS')")
                checks=four.verify(candidate,rejected)
                self.assertEqual(len(checks),1)
                self.assertFalse(checks[0]["matched"])
