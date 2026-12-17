import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

import studio
import workspace11
import codebase14


class CodebaseTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,"ROOT",self.root/"duo"))
        work=self.root/"project"
        work.mkdir()
        workspace11.configure("a",{"path":str(work)})
        workspace11.configure("b",{"path":str(work)})
        self.work=work

    def test_scope_and_fixed_cli_arguments(self):
        seen=[]
        def fake(args,**kw):
            seen.append((args,kw["env"]["CBM_CACHE_DIR"]))
            self.assertEqual(kw["cwd"],self.work)
            self.assertNotIn("OPENAI_API_KEY",kw["env"])
            kw["stdout"].write(json.dumps({"content":[{"type":"text","text":"fixture"}]}).encode())
            return subprocess.CompletedProcess(args,0)
        with patch("shutil.which",return_value="/mock/codebase-memory-mcp"),patch("subprocess.run",side_effect=fake),patch.dict(os.environ,{"OPENAI_API_KEY":"fixture-do-not-forward"}):
            codebase14.invoke("a","index")
            codebase14.invoke("b","search",project="p",symbol="Handler.foo")
            self.assertNotEqual(seen[0][1],seen[1][1])
            self.assertEqual(seen[0][0][1:],["cli","--json","index_repository","--repo-path",str(self.work)])
            self.assertIn(r"Handler\.foo",seen[1][0])
            with self.assertRaises(ValueError):
                codebase14.invoke("a","search",project="p",symbol=".*")
            with self.assertRaises(ValueError):
                codebase14.invoke("a","delete_project")
            self.assertEqual(len(seen),2)

    def test_missing_cli_and_unknown_output_block(self):
        with patch("shutil.which",return_value=None):
            with self.assertRaises(ValueError):codebase14.invoke("a","index")
        def invalid(args,**kw):
            kw["stdout"].write(b'not JSON')
            return subprocess.CompletedProcess(args,0)
        with patch("shutil.which",return_value="/mock/codebase-memory-mcp"),patch("subprocess.run",side_effect=invalid):
            with self.assertRaises(ValueError):codebase14.invoke("a","list")

if __name__=="__main__":
    unittest.main()
