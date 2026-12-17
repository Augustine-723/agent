import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import Duo
import agent9
import herdr14
import orca14
import research117
import studio


class OrcaTransport(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, "ROOT", self.root/"state"))
        self.workspace = self.root/"operator workspace"
        self.workspace.mkdir()
        self.cli = self.root/"orca-ide"
        self.cli.write_text("#!"+sys.executable+"\n"
            "import json, os, subprocess, sys\n"
            "a=sys.argv[1:]\n"
            "assert a[:4]==['terminal','create','--environment','local']\n"
            "assert a[a.index('--worktree')+1]=='path:'+os.getcwd()\n"
            "assert not os.environ.get('ORCA_ENVIRONMENT')\n"
            "subprocess.run(a[a.index('--command')+1],shell=True,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
            "print(json.dumps({'result':{'terminal':{'handle':'fixture-handle'}}}))\n")
        self.cli.chmod(0o700)
        self.enterContext(patch.dict(os.environ, {"DUO_RUNTIME":"orca",
            "DUO_ORCA_WORKSPACE":str(self.workspace), "ORCA_ENVIRONMENT":"remote-fixture"}))
        self.enterContext(patch.object(orca14.shutil,"which",return_value=str(self.cli)))
        Duo.initialize_runtime()

    def test_real_worker_command_once_fake_orca_cli(self):
        folder = self.root/"model ; test"
        folder.mkdir()
        argv=[sys.executable,"-c","from pathlib import Path; p=Path('proof'); p.write_text((p.read_text() if p.exists() else '')+'x')"]
        herdr14.start_once(folder,"duo-test",argv,transport="orca",workspace=str(self.workspace))
        herdr14.start_once(folder,"duo-test",argv,transport="orca",workspace=str(self.workspace))
        self.assertEqual((folder/"proof").read_text(),"x")
        self.assertEqual(research117.read_json(folder/"launch.json")["handle"],"fixture-handle")

    def test_uncertain_launch_never_falls_back(self):
        folder=self.root/"unknown"
        folder.mkdir()
        with patch.object(orca14,"launch",side_effect=subprocess.TimeoutExpired("orca",20)) as launch:
            herdr14.start_once(folder,"duo-test",[],transport="orca",workspace=str(self.workspace))
            herdr14.start_once(folder,"duo-test",[],transport="orca",workspace=str(self.workspace))
            self.assertEqual(launch.call_count,1)
        self.assertIsNone(research117.read_json(folder/"launch.json")["exit"])

    def test_persisted_transport_survives_restart_and_setting_change(self):
        job=agent9.api(dict(action="new",topic="orca-test",goal="準備草稿",managed=True,
                            adaptive=True,workflow="duo-agent",prefer="o"))
        def launch(root,pending):
            folder=herdr14.model_folder(root,pending)
            (folder/"launch.claim").mkdir(exist_ok=True)
        with patch.object(herdr14,"launch_model",side_effect=launch):
            agent9.tick(job["id"])
            with studio.db() as c:
                record=agent9.get(c,job["id"])
                pending=record["assistant118"]["pending_model14"]
                self.assertEqual(pending["transport"],"orca")
                self.assertEqual(pending["workspace"],str(self.workspace))
                record.update(state="busy")
                agent9.save(c,record)
            with patch.dict(os.environ,{"DUO_RUNTIME":"local"}):
                Duo.initialize_runtime()
                with studio.db() as c:
                    record=agent9.get(c,job["id"])
                    self.assertEqual(record["assistant118"]["pending_model14"],pending)
                    record.update(due=0)
                    agent9.save(c,record)
                folder=herdr14.model_folder(studio.ROOT,pending)
                result={"action":"plan","reason":"草稿","instructions":"起草","verify":"查核",
                        "target_files":[],"verify_commands":[],"deliverable":"draft"}
                with patch("accounts.invoke",return_value=json.dumps(result)) as model:
                    herdr14.model_worker(folder)
                    herdr14.model_worker(folder)
                    self.assertEqual(model.call_count,1)
                agent9.tick(job["id"])
                with studio.db() as c:
                    record=agent9.get(c,job["id"])
                    self.assertEqual(record["calls"],1)
                    self.assertEqual(record["assistant118"]["stage"],"implement")

    def test_missing_workspace_blocks_before_launch_claim(self):
        folder=self.root/"missing"
        folder.mkdir()
        with self.assertRaises(ValueError):
            herdr14.start_once(folder,"test",[],transport="orca",workspace=str(folder/"absent"))
        self.assertFalse((folder/"launch.claim").exists())

    def test_execution_scheduler_through_orca(self):
        # Actual supervisor and tool process; only the external Orca CLI is a fixture.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"acceptance"))
        try:
            import live_orca
            result=live_orca.run(self.root/"acceptance")
            self.assertEqual(result["status"],"PASS",result)
            self.assertEqual(result["model_calls"],0)
        finally:
            sys.path.pop(0)
