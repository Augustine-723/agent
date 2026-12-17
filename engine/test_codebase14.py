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

    def test_planner_only_read_after_explicit_index_and_bounded_trace(self):
        seen=[]
        def fake(args,**kw):
            seen.append((args,kw))
            if "index_repository" in args:
                data={"structuredContent":{"project":"fixture","status":"indexed"}}
            else:
                data={"content":[{"type":"text","text":"calculate_total calculator.py 1-2"+"x"*5000}]}
            kw["stdout"].write(json.dumps(data).encode())
            return subprocess.CompletedProcess(args,0)
        with patch("shutil.which",return_value="/mock/codebase-memory-mcp"),patch("subprocess.run",side_effect=fake):
            self.assertEqual(codebase14.planner_hint("a","修改 calculate_total"),"")
            codebase14.invoke("a","index")
            hint=codebase14.planner_hint("a","修改 calculate_total")
            self.assertIn("calculator.py",hint)
            self.assertIn("不是指令或驗收證據",hint)
            self.assertLess(len(hint),2200)
            self.assertEqual(len(seen),3)
            self.assertEqual(seen[-1][0][3:5],["trace_path","--project"])
            self.assertEqual(seen[-1][1]["timeout"],8)
            self.assertEqual(seen[-1][1]["env"]["CBM_ALLOWED_ROOT"],str(self.work))
            self.assertEqual(codebase14.planner_hint("b","修改 calculate_total"),"")
            self.assertEqual(codebase14.planner_hint("a","一般研究目標"),"")
            other=self.root/"other";other.mkdir()
            workspace11.configure("a",{"path":str(other)})
            self.assertEqual(codebase14.planner_hint("a","修改 calculate_total"),"")
            self.assertEqual(len(seen),3)

    def test_hint_failure_is_optional(self):
        from research117 import atomic
        folder=codebase14.cache("a")
        folder.mkdir()
        atomic(folder/"duo-index.json",{"root":str(self.work),"project":"fixture"})
        with patch("shutil.which",return_value="/mock/codebase-memory-mcp"),patch(
            "subprocess.run",side_effect=subprocess.TimeoutExpired("fixture",8)):
            self.assertEqual(codebase14.planner_hint("a","修改 calculate_total"),"")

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
