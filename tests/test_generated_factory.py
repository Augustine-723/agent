import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"acceptance"))
import live_generated_factory as generated
import execution11
import factory14
import tools14


class GeneratedFactory(unittest.TestCase):
    def fixture(self, root):
        source=Path(__file__).resolve().parents[1]/"acceptance"/"factory.example.json"
        candidate=root/"factory.json"
        candidate.write_bytes(source.read_bytes())
        folder=root/"checks"
        folder.mkdir()
        return candidate,folder

    def test_full_registry_lifecycle_and_pending_revocation(self):
        calls=[]
        def fake_docker(env,cfg,work,prefix,entry,args,logfile,publish,cancel,**kwargs):
            self.assertEqual(env["backend"],"factory")
            self.assertEqual(set(p.name for p in work.iterdir()),{"run.py","input.json"})
            self.assertEqual(env["image"],"sha256:"+"a"*64)
            rows=json.loads((work/"input.json").read_text())
            calls.append(rows)
            logs={"combined":"step.log","stdout":"step.stdout.log","stderr":"step.stderr.log"}
            for name in logs.values():
                (logfile.parent/name).write_text(json.dumps(generated.oracle(rows)) if name!=logs["stderr"] else "")
            return dict(exit=0,pid=123,argv=["docker","run"],started_at=1,ended_at=2,
                        elapsed_s=1,logs=logs,backend="factory",log="")
        with tempfile.TemporaryDirectory() as tmp:
            candidate,folder=self.fixture(Path(tmp))
            with patch.object(factory14,"inspect_image",return_value="sha256:"+"a"*64), \
                 patch.object(execution11,"run",side_effect=fake_docker), \
                 patch("accounts.invoke",side_effect=AssertionError("verification must not use a model")):
                checks=generated.verify(candidate,folder)
            self.assertEqual(len(checks),11,checks)
            self.assertTrue(all(check["matched"] for check in checks),checks)
            self.assertEqual(len(calls),7) # 3 fixtures + 3 hidden + 1 supervised, no revoked run
            self.assertEqual(tools14.approved(folder/"test-registry",generated.TOPIC),{})
            self.assertEqual(json.loads((folder/"tool-checks.json").read_text())[-1]["case"],"queued-revoked-blocked")

    def test_failed_hidden_case_cannot_approve(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate,folder=self.fixture(Path(tmp))
            config={"image":"fixture"}
            with patch.object(factory14,"review",return_value={"passed":True,"sha256":"a"}), \
                 patch.object(factory14,"reviewed",return_value=config), \
                 patch.object(factory14,"execute",return_value=({"exit":0},{"unique":999,"total":0})), \
                 patch.object(tools14,"approve_factory") as approve:
                checks=generated.verify(candidate,folder)
                approve.assert_not_called()
            self.assertFalse(checks[-1]["matched"])
            self.assertEqual(checks[-1]["case"],"hidden-0")

    def test_shared_memory_blocks_live_benchmark_before_model(self):
        benchmark=generated.benchmark
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"run"
            with patch.dict("os.environ",{"DUO_MEMORY_ROOT":str(Path(tmp)/"production-memory")}), \
                 patch("accounts.invoke") as model:
                result=benchmark.run(target,"o","gpt-6.2-sol",30)
            model.assert_not_called()
            self.assertEqual(result["status"],"BLOCKED")
            self.assertIn("DUO_MEMORY_ROOT",result["note"])
            self.assertFalse((target/"state").exists())
            self.assertTrue((target/"report.json").is_file())

    def test_fixed_candidate_contract(self):
        self.assertEqual(generated.COMMAND,["tool","factory.validate","factory.json","out/factory.json"])
        self.assertEqual(generated.oracle([{"id":"a","value":1},{"id":"a","value":-2}]),{"unique":1,"total":-2})
