import ast
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addons" / "duo_workbench"


def load_bridge():
    spec = spec_from_file_location("duo_bridge", ADDON / "bridge.py")
    bridge = module_from_spec(spec)
    spec.loader.exec_module(bridge)
    return bridge


bridge = load_bridge()
sync_spec = spec_from_file_location("duo_sync", ADDON/"sync.py")
sync = module_from_spec(sync_spec)
sync_spec.loader.exec_module(sync)
sys.path.insert(0, str(ROOT / "engine"))
import Duo
import agent9
import duoctl
import studio


def request(method="GET", payload=None, **headers):
    if isinstance(payload, dict):
        payload = json.dumps(payload).encode()
    payload = payload or b""
    return SimpleNamespace(
        method=method, stream=BytesIO(payload), content_length=len(payload),
        host_url="https://work.example.test/", mimetype="application/json",
        headers={"Origin":"https://work.example.test", **headers},
    )


def read_response(result):
    status, media, body, close = result
    try:
        return status, media, body if isinstance(body,str) else b"".join(body).decode()
    finally:
        if close:
            close()


class UpstreamConfigTest(unittest.TestCase):
    def test_default_and_development_port(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(load_bridge().UPSTREAM, "127.0.0.1:18747")
        with patch.dict(os.environ, {"DUO_UPSTREAM_PORT": "18748"}):
            self.assertEqual(load_bridge().UPSTREAM, "127.0.0.1:18748")

    def test_rejects_invalid_ports_and_remote_hosts(self):
        for port in ("", "0", "65536", "example.com:18748", "127.0.0.2:18748", " 18748"):
            with self.subTest(port=port), patch.dict(os.environ, {"DUO_UPSTREAM_PORT": port}):
                with self.assertRaises(ValueError):
                    load_bridge()


class BridgeTest(unittest.TestCase):

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(studio, "ROOT", Path(temp)))
        Duo.initialize_runtime()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Duo.Handler)
        self.host = f"127.0.0.1:{server.server_port}"
        self.enterContext(patch.object(Duo, "host", self.host, create=True))
        self.enterContext(patch.object(bridge, "UPSTREAM", self.host))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def test_existing_topic_is_visible_through_proxy_and_proxy_can_queue_task(self):
        conn = HTTPConnection(self.host)
        self.addCleanup(conn.close)
        conn.request("POST", "/chat114",
                     json.dumps({"action":"write","id":"source-topic","revision":0,
                                 "body":{"title":"保留的主題","rows":[]}}),
                     {"Content-Type":"application/json", "Origin":"http://"+self.host})
        original = conn.getresponse()
        self.assertEqual(original.status,200)
        original.read()
        status, _, body = read_response(bridge.relay(request("POST",{"action":"sync","known":{}}),"chat114"))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)["answer"]["changes"][0]["body"]["title"],"保留的主題")
        status, _, body = read_response(bridge.relay(request("POST", {
            "action":"new","topic":"source-topic","managed":True,"adaptive":True,
            "workflow":"duo-agent","goal":"檢查 Odoo 入口的任務排程","prefer":"o",
        }),"agent9"))
        queued = json.loads(body)["answer"]
        self.assertEqual(status,200)
        self.assertEqual(queued["state"],"queued")
        status, _, body = read_response(bridge.relay(request("POST",{"action":"get","id":queued["id"]}),"agent9"))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)["answer"]["id"],queued["id"])

    def test_shared_memory_gate_visible_through_existing_odoo_proxy(self):
        from shared_memory14 import Vault
        import os
        vault=Vault(studio.ROOT/"memory-vault")
        ref=vault.save("memory-topic","95%","proposal","target")
        with patch.dict(os.environ,{"DUO_MEMORY_ROOT":str(vault.root)}):
            result=duoctl.run(["memory-status","memory-topic"],base="http://"+self.host)
            self.assertEqual(result["status"],"NEEDS_USER")
            job=agent9.api({"action":"new","topic":"memory-topic","managed":True,
                            "workflow":"duo-agent","adaptive":True,"goal":"Run verified study","prefer":"o"})
            with patch("accounts.invoke") as invoke:
                agent9.tick(job["id"])
                invoke.assert_not_called()
            result=agent9.api({"action":"get","id":job["id"]})
            self.assertEqual(result["state"],"blocked")
            self.assertEqual(result["blockCode"],"shared-memory")
            mapped=sync.result_fields(result)
            self.assertEqual(mapped["duo_stage"],"blocked")
            self.assertIn("共享記憶",mapped["duo_result"])
            self.assertEqual(result["sharedMemorySave"],"saved")
            vault.review_proposal("memory-topic",ref,True)
            self.assertEqual(duoctl.run(["memory-status","memory-topic"],base="http://"+self.host)["status"],"READY")

    def test_cli_and_odoo_share_one_job(self):
        base='http://'+self.host
        conn=HTTPConnection(self.host)
        self.addCleanup(conn.close)
        conn.request('POST','/chat114',json.dumps({'action':'write','id':'cli-topic','revision':0,
                     'body':{'title':'CLI integration','rows':[]}}),
                     {'Content-Type':'application/json','Origin':base})
        response=conn.getresponse()
        self.assertEqual(response.status,200)
        response.read()
        self.assertIn({'id':'cli-topic','title':'CLI integration'},duoctl.run(['topics'],base=base))
        job=duoctl.run(['submit','cli-topic','建立工具 CLI'],base=base)
        self.assertEqual(duoctl.run(['status',job['id']],base=base)['state'],'queued')
        status,_,body=read_response(bridge.relay(request('POST',{'action':'odoo-discover','cursor':0}),'agent9'))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['answer']['items'][0]['id'],job['id'])
        status,_,body=read_response(bridge.relay(request('POST',{'action':'get','id':job['id']}),'agent9'))
        self.assertEqual(json.loads(body)['answer']['id'],job['id'])
        self.assertEqual(duoctl.run(['pause',job['id']],base=base)['state'],'paused')
        self.assertEqual(duoctl.run(['resume',job['id']],base=base)['state'],'queued')
        self.assertEqual(len(duoctl.run(['jobs','cli-topic'],base=base)),1)
        self.assertIn('status',[tool['name'] for tool in duoctl.run(['tools'])])

    def test_upload_and_page_keep_mount_path(self):
        status, _, page = read_response(bridge.relay(request(),""))
        self.assertEqual(status,200)
        self.assertIn("14.0.0-rc4",page)
        self.assertIn("fetch('./stream'",page)
        self.assertIn('src="./math/',page)
        fixture = request("POST",b"From: test@example.org\r\nSubject: Odoo bridge\r\n\r\nSample text.",
                          **{"X-Duo-Filename":"test.eml","X-Duo-Topic":"source-topic"})
        fixture.mimetype = "application/octet-stream"
        status, _, body = read_response(bridge.relay(fixture,"personal/source"))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)["answer"]["count"],1)

    def test_shared_scoped_memory_through_proxy_and_direct_http(self):
        payload={'action':'memory-save','scope':'project','topic':'memory-topic',
                 'key':'metric','body':'proof 90%','revision':0}
        status,_,body=read_response(bridge.relay(request('POST',payload),'personal'))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['answer'][0]['revision'],1)
        conn=HTTPConnection(self.host)
        self.addCleanup(conn.close)
        conn.request('POST','/personal',json.dumps({'action':'memory-list','scope':'project','topic':'memory-topic'}),
                     {'Content-Type':'application/json','Origin':'http://'+self.host})
        res=conn.getresponse()
        self.assertEqual(res.status,200)
        self.assertEqual(json.load(res)['answer'][0]['body'],'proof 90%')
        status,_,body=read_response(bridge.relay(request('POST',{'action':'memory-list','scope':'project','topic':'other'}),'personal'))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['answer'],[])

    def test_rejects_offsite_post_and_unlisted_routes_before_forwarding(self):
        with patch.object(bridge,"HTTPConnection") as connection:
            self.assertEqual(bridge.relay(request("POST",{"action":"get"},Origin="https://elsewhere.test"),"agent9")[0],403)
            self.assertEqual(bridge.relay(request(),"math/../secret.js")[0],404)
            self.assertEqual(bridge.relay(request("POST",{"action":"get"}),"unlisted")[0],404)
            too_large = request("POST",{"action":"get"})
            too_large.content_length = 40_000_001
            self.assertEqual(bridge.relay(too_large,"agent9")[0],413)
            connection.assert_not_called()

    def test_unavailable_runtime_returns_503(self):
        with patch.object(bridge,"HTTPConnection") as connection:
            connection.return_value.request.side_effect = ConnectionRefusedError()
            self.assertEqual(bridge.relay(request(),"")[0],503)
            connection.return_value.close.assert_called_once()

    def test_follow_up_dispatch_preserves_topic_and_existing_jobs(self):
        first = bridge.agent_request(sync.new_job("a"*32,"第一筆研究"))
        bridge.agent_request({"action":"stop","id":first["id"]})
        second_payload = sync.new_job("b"*32,"接續研究",first["topic"],first["id"])
        second = bridge.agent_request(second_payload)
        self.assertEqual(second["topic"],first["topic"])
        self.assertNotEqual(first["id"],second["id"])
        self.assertEqual(bridge.agent_request(second_payload)["id"],second["id"])
        with studio.db() as c:
            self.assertEqual(agent9.get(c,second["id"])["parent"],first["id"])
            self.assertEqual(c.execute("SELECT count(*) FROM topics114").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM agent9").fetchone()[0],2)

    def test_erp_job_request_is_idempotent_and_decisions_round_trip(self):
        key = "e"*32
        payload = sync.new_job(key,"測試從 ERP 交辦及回覆")
        created = bridge.agent_request(payload)
        repeated = bridge.agent_request(payload)
        self.assertEqual(created["id"],repeated["id"])
        with studio.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM agent9").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM topics114 WHERE id=?",("odoo-"+key,)).fetchone()[0],1)
        with self.assertRaisesRegex(bridge.DuoRequestError,"另一份需求"):
            bridge.agent_request({**payload,"goal":"變更已提交的需求"})
        with patch("accounts.invoke",return_value=json.dumps({
            "action":"clarify","reason":"規格互斥","question":"選每週或每日？","recommendation":"先用每日",
        })):
            agent9.tick(created["id"])
        read = bridge.agent_request({"action":"get","id":created["id"]})
        mapped = sync.result_fields(read)
        self.assertEqual(mapped["duo_stage"],"decision")
        self.assertEqual(mapped["duo_question"],"選每週或每日？")
        result = bridge.agent_request({"action":"answer","id":created["id"],
                                       "question_id":mapped["duo_question_id"],"answer":"用每日"})
        self.assertEqual(sync.result_fields(result)["duo_stage"],"active")
        self.assertEqual(result["assistant"]["answers"][0]["answer"],"用每日")


class AddonFilesTest(unittest.TestCase):

    def test_odoo_manifest_declares_group_and_menu(self):
        manifest = ast.literal_eval((ADDON/"__manifest__.py").read_text())
        self.assertIn("web",manifest["depends"])
        self.assertTrue(manifest["application"])
        group, menu, task_view, cron = (ElementTree.parse(ADDON/path).getroot() for path in manifest["data"])
        self.assertEqual(group.find("record[@id='group_operator']").attrib["model"],"res.groups")
        self.assertEqual(menu.find("menuitem").attrib["groups"],"duo_workbench.group_operator")
        self.assertEqual(menu.find("record/field[@name='url']").text,"/duo/")
        self.assertIn("project",manifest["depends"])
        self.assertEqual(task_view.find("record/field[@name='inherit_id']").attrib["ref"],"project.view_task_form2")
        self.assertEqual(cron.find("record/field[@name='code']").text,"model._cron_duo_sync()")

    def test_status_projection_requires_matching_test_revision_for_approval(self):
        revision = {"sha256":"a"*64}
        task = {"id":"test-id","status":"ACCEPTED","revision":revision,"validation":{
            "valid":True,"revision":revision,"artifacts":{"out/result.json":{"sha256":"b"*64}}}}
        job = {"id":"job-id","state":"done","report":"通過","note":"執行中","experiment":task}
        fields = sync.result_fields(job)
        self.assertEqual(fields["duo_result"], "通過")
        self.assertEqual(fields["duo_revision"],revision["sha256"])
        self.assertIn("out/result.json",fields["duo_evidence"])
        self.assertIn("GitHub CI · CI_PASS",sync.result_fields({**job,"ci":{"status":"CI_PASS","pr":7}})["duo_evidence"])
        self.assertFalse(sync.result_fields({**job,"state":"queued"})["duo_revision"])
        approval={"revision":revision["sha256"],"receipt":"r1"}
        matched={"duo_approved_revision":revision["sha256"],"duo_approved_by":8,"duo_approval_receipt":"r1"}
        self.assertEqual(sync.approval_fields(fields,approval,"r1",8),matched)
        self.assertEqual(sync.approval_fields(fields,approval,"old",8),{**matched,"duo_approved_by":False})
        cleared={"duo_approved_revision":False,"duo_approved_by":False,"duo_approval_receipt":False}
        self.assertEqual(sync.approval_fields({"duo_revision":False},approval,"r1",8),cleared)
        self.assertEqual(sync.approval_fields(fields,None,"r1",8),cleared)
        self.assertFalse(sync.result_fields({**job,"experiment":{**task,"revision":{"sha256":"other"}}})["duo_revision"])


if __name__ == "__main__":
    unittest.main()
