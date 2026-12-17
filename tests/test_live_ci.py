import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"acceptance"))
import live_ci
import execution11


class LiveCI(unittest.TestCase):
    def test_seed_real_git_and_execution_without_a_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"fixture"
            def launch_fixture(state,owner,task):
                bundle=live_ci.research117.stage_snapshot(state,owner,task)
                task["attempt"]=1
                folder=live_ci.research117.task_dir(state,task["id"])/"attempt-1"
                folder.mkdir(parents=True)
                live_ci.research117.atomic(folder/"request.json",{**bundle,"spec":task["spec"],"attempt":1})
                live_ci.research117.transition(task,"RUNNING")
                env={"backend":"native","python":sys.executable,"gpu":False}
                with patch.object(execution11,"choose",return_value=env):
                    live_ci.research117.supervise(folder)
            with patch.object(live_ci.studio,"ROOT",Path(tmp)/"untouched"), \
                 patch("research117.launch",side_effect=launch_fixture), \
                 patch("accounts.invoke",side_effect=AssertionError("no model in fixture")) as model:
                result=live_ci.prepare(root,"fixture/duo-ci-acceptance-test","g","gemini-4-hydrogen-low",30)
                model.assert_not_called()
            self.assertEqual(result["status"],"READY_FOR_PR",result)
            self.assertEqual(result["model_calls"],0)
            self.assertEqual(result["binding"]["head"],live_ci.delivery120.git(root/"repo","rev-parse","HEAD").decode().strip())
            self.assertEqual(result["binding"]["base"],live_ci.delivery120.git(root/"repo","rev-parse","main").decode().strip())
            self.assertEqual((root/"repo/app.py").read_text(),live_ci.BAD)
            self.assertEqual(json.loads((root/"prepare.json").read_text())["task"],result["task"])
