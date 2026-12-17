import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from shared_memory14 import Vault
import memory_runtime14
from memory_sync14 import autosync
from memory_client_config14 import config
from environment_manifest14 import inventory,docker_blueprint


class MemoryIntegration(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.v=Vault(self.root/"vault")

    def test_gate_and_milestone(self):
        with patch.dict(os.environ,{"DUO_MEMORY_ROOT":str(self.v.root)}):
            self.assertIsNone(memory_runtime14.gate({"topic":"sumo"}))
            ref=self.v.save("sumo","95%","proposal","target")
            self.assertIsNotNone(memory_runtime14.gate({"topic":"sumo"}))
            self.assertIsNone(memory_runtime14.gate({"topic":"other"}))
            self.assertIsNone(memory_runtime14.gate({"topic":"sumo","collection14":True}))
            self.v.review_proposal("sumo",ref,True)
            self.assertIsNone(memory_runtime14.gate({"topic":"sumo"}))
            job=dict(id="demo-1",topic="sumo",state="done",report="password: SECRET",
                     experiment117={"id":"task-1","status":"ACCEPTED","validation":{"valid":True}})
            self.assertEqual(memory_runtime14.milestone(job),"saved")
            self.assertEqual(memory_runtime14.milestone(job),"saved")
            rows=[e for e in self.v.entries("sumo") if e["kind"]=="progress"]
            self.assertEqual(len(rows),1)
            self.assertNotIn("SECRET",rows[0]["text"])
            self.assertIn("task-1",rows[0]["text"])

    def test_auto_sync_allowlist(self):
        def git(*args,cwd=None):
            return subprocess.run(["git",*map(str,args)],cwd=cwd,check=True,capture_output=True,text=True)
        remote=self.root/"remote.git"
        git("init","--bare","--initial-branch=main",remote)
        git("clone",remote,self.v.root)
        git("config","user.name","Duo",cwd=self.v.root);git("config","user.email","duo@example.invalid",cwd=self.v.root)
        (self.v.root/"README.md").write_text("private memory",encoding="utf-8")
        git("add","README.md",cwd=self.v.root);git("commit","-m","init",cwd=self.v.root)
        git("push","-u","origin","main",cwd=self.v.root)
        ref=self.v.handoff("sumo","Start experiment",[])
        self.assertEqual(autosync(self.v)["status"],"synced")
        other=self.root/"other"
        git("clone",remote,other)
        self.assertEqual(Vault(other).resume("sumo")["heads"][0]["ref"],ref)
        (self.v.root/"credentials.txt").write_text("not for git",encoding="utf-8")
        self.v.save("sumo","next step")
        self.assertEqual(autosync(self.v)["status"],"review-required")
        self.assertIn("?? credentials.txt",git("status","--porcelain",cwd=self.v.root).stdout)

    def test_configs(self):
        result=config(self.v.root,"sumo",auto_sync=True)
        import tomllib
        raw=tomllib.loads(result["codex_toml"])["mcp_servers"]["duo-memory"]
        self.assertIn("--auto-sync",raw["args"])
        self.assertEqual(raw["args"],result["antigravity_json"]["mcpServers"]["duo-memory"]["args"])

    def test_environment(self):
        work=self.root/"project"
        work.mkdir()
        lock=work/"requirements.lock"
        lock.write_text("example==1.2.3 --hash=sha256:"+"a"*64+"\n",encoding="utf-8")
        before=lock.read_bytes()
        data=inventory(work)
        self.assertIn("requirements.lock",data["manifests"])
        base="python:3.12-slim@sha256:"+"b"*64
        result=docker_blueprint(base,lock)
        self.assertIn("--require-hashes",result)
        self.assertIn("USER 65534:65534",result)
        self.assertFalse((work/"Dockerfile").exists())
        self.assertEqual(before,lock.read_bytes())
        with self.assertRaises(ValueError):
            docker_blueprint("python:latest",lock)
        lock.write_text("git+https://example.invalid/private",encoding="utf-8")
        with self.assertRaises(ValueError):
            docker_blueprint(base,lock)

if __name__=="__main__":
    unittest.main()
