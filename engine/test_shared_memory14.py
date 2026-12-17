import asyncio
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from shared_memory14 import Vault, context
from shared_memory_cli14 import legacy_preview, legacy_import, sync


class SharedMemoryTest(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.v=Vault(self.root/"vault")

    def test_handoff_is_shared_and_scoped(self):
        first=self.v.handoff("sumo","Baseline 7/16. Next: paired evaluation.",[])
        other=Vault(self.v.root)
        self.assertEqual(other.resume("sumo")["heads"][0]["ref"],first)
        self.assertEqual(other.resume("intersection")["heads"],[])
        second=other.handoff("sumo","Evaluation run saved: evidence.csv",[first])
        self.assertEqual(self.v.resume("sumo")["heads"][0]["ref"],second)
        with self.assertRaises(ValueError):
            self.v.handoff("sumo","Stale change",[first])
        self.assertNotIn("Baseline",str(self.v.search("intersection","Baseline")))
        with patch.dict(os.environ,{"DUO_MEMORY_ROOT":str(self.v.root)}):
            self.assertIn("evidence.csv",context("sumo","evaluation"))

    def test_bilingual_retrieval_returns_deep_excerpt_and_provenance(self):
        ref=self.v.save("sumo","雜訊 "*1200+"獨特的碰撞風險校準指標 42")
        self.v.save("robot","collision 其他專案秘密")
        pending=self.v.save("sumo","collision 未核准提案","proposal","metric")
        hits=self.v.search("sumo","collision risk")
        self.assertEqual(hits[0]["ref"],ref)
        self.assertGreater(hits[0]["offset"],0)
        self.assertIn("碰撞風險",hits[0]["text"])
        self.assertNotIn("未核准提案",str(hits))
        self.assertNotIn("其他專案秘密",str(hits))
        self.v.review_proposal("sumo",pending,True)
        self.assertIn("未核准提案",str(self.v.search("sumo","collision")))
        folder=self.v.folder("sumo")
        (folder/"PROFILE.md").write_text("collision\npassword: secret",encoding="utf-8")
        self.assertNotIn("password",str(self.v.search("sumo","collision")))

    def test_decision_needs_user_and_explicit_resolution(self):
        first=self.v.save("sumo","95%","proposal","target")
        self.assertEqual(self.v.resume("sumo")["status"],"NEEDS_USER")
        self.v.review_proposal("sumo",first,True)
        second=self.v.save("sumo","90%","proposal","target")
        self.v.review_proposal("sumo",second,True)
        self.assertEqual(self.v.decisions("sumo")["conflicts"],["target"])
        refs=[e["ref"] for e in self.v.entries("sumo")]
        self.v.resolve_decision("sumo","target","95%",refs)
        self.assertEqual(self.v.resume("sumo")["status"],"READY")
        self.assertEqual(self.v.decisions("sumo")["approved"],{"target":"95%"})

    def test_personal_proposal_and_scope(self):
        with self.assertRaises(ValueError):
            self.v.save(None,"new preference")
        with self.assertRaises(ValueError):
            self.v.save("sumo","new rule","approved")
        ref=self.v.save(None,"繁體中文","proposal","language")
        self.assertEqual(self.v.resume("sumo")["status"],"NEEDS_USER")
        self.v.review_proposal(None,ref,True)
        self.assertEqual(self.v.resume("robot")["personal"]["decisions"]["approved"],{"language":"繁體中文"})

    def test_invalid_path_and_credential(self):
        for project in ("../robot","a/b","..",""):
            with self.assertRaises(ValueError):
                self.v.save(project,"data")
        with self.assertRaises(ValueError):
            self.v.save("sumo","password: secret")
        if os.name!="nt":
            self.v.root.mkdir()
            (self.v.root/"projects").symlink_to(self.root,target_is_directory=True)
            with self.assertRaises(ValueError):
                self.v.save("sumo","data")

    def test_editable_markdown_and_legacy_preview(self):
        folder=self.v.folder(None)
        folder.mkdir(parents=True)
        (folder/"PROFILE.md").write_text("Manual user note",encoding="utf-8")
        self.assertIn("Manual user note",str(self.v.read(None)))
        db=self.root/"studio.sqlite"
        with sqlite3.connect(db) as c:
            c.execute("CREATE TABLE duo_memory14(topic,name,label,body,revision,updated)")
            c.execute("INSERT INTO duo_memory14 VALUES('sumo','x','Target','95%',1,0)")
            c.execute("INSERT INTO duo_memory14 VALUES('sumo','y','Deleted','',2,0)")
        before=db.read_bytes()
        self.assertEqual(len(legacy_preview(db)),1)
        self.assertEqual(legacy_import(self.v,db)["imported"],1)
        self.assertEqual(legacy_import(self.v,db)["existing"],1)
        self.assertEqual(self.v.resume("sumo")["status"],"NEEDS_USER")
        self.assertEqual(db.read_bytes(),before)

    def test_git_offline_divergence_and_reconciliation(self):
        remote=self.root/"remote.git"
        a=self.v.root
        b=self.root/"second"
        def git(*args,cwd=None):
            return subprocess.run(["git",*map(str,args)],cwd=cwd,check=True,capture_output=True,text=True)
        git("init","--bare","--initial-branch=main",remote)
        git("clone",remote,a)
        for key,val in (("user.name","Duo Test"),("user.email","duo@example.invalid")):
            git("config",key,val,cwd=a)
        first=self.v.handoff("sumo","First",[])
        git("add",".",cwd=a); git("commit","-m","first",cwd=a); git("push","-u","origin","main",cwd=a)
        git("clone",remote,b)
        git("config","user.name","Duo Test",cwd=b);git("config","user.email","duo@example.invalid",cwd=b)
        self.v.handoff("sumo","offline A",[first])
        Vault(b).handoff("sumo","offline B",[first])
        for path in (a,b):
            git("add",".",cwd=path);git("commit","-m","branch",cwd=path)
            sync(path)
        sync(a)
        state=self.v.resume("sumo")
        self.assertEqual(state["status"],"NEEDS_USER")
        self.assertEqual(len(state["heads"]),2)
        refs=[e["ref"] for e in state["heads"]]
        self.v.resolve_handoff("sumo","User reconciled A and B",refs)
        self.assertEqual(self.v.resume("sumo")["status"],"READY")

    def test_mcp_real_stdio_sessions(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exchange():
            params=StdioServerParameters(command=sys.executable,args=[
                str(Path(__file__).with_name("shared_memory_mcp14.py")),
                "--vault",str(self.v.root),"--project","sumo"])
            for i in range(3):
                async with stdio_client(params) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        names={t.name for t in (await session.list_tools()).tools}
                        self.assertEqual(len(names),6)
                        self.assertNotIn("review_proposal",names)
                        if i==0:
                            out=await session.call_tool("memory_handoff",{"text":"real MCP handoff","expected":[]})
                            self.assertFalse(out.isError,str(out))
                        else:
                            out=await session.call_tool("memory_resume",{})
                            self.assertFalse(out.isError,str(out))
                            self.assertIn("real MCP handoff",str(out))
        asyncio.run(exchange())


if __name__=="__main__":
    unittest.main()
