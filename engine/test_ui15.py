import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import Duo
import scheduler15
import studio


class FrontendPolishAndSchedulerApiTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, 'ROOT', self.root / 'state'))
        Duo.initialize_runtime()
        self.server = Duo.ThreadingHTTPServer(('127.0.0.1', 0), Duo.Handler)
        self.port = self.server.server_address[1]
        self.enterContext(patch.object(Duo, 'host', f'127.0.0.1:{self.port}', create=True))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

    def _post(self, path, payload, origin=None):
        host = f'127.0.0.1:{self.port}'
        req = urllib.request.Request(
            f'http://{host}{path}',
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'Host': host,
                'Origin': origin or f'http://{host}',
            },
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))

    def test_page_embeds_polished_css_and_scheduler_panel_js(self):
        self.assertIn('backdrop-filter:blur(12px)', Duo.PAGE)
        self.assertIn('scheduler15Panel', Duo.PAGE)
        self.assertIn('autoGrowQuestion15', Duo.PAGE)
        self.assertIn('initZenAgent15', Duo.PAGE)
        self.assertNotIn('detectIntent15', Duo.PAGE)
        self.assertIn('html.zen15', Duo.PAGE)
        self.assertNotIn('zenRoutePill15', Duo.PAGE)
        self.assertNotIn('zenModeSwitch15', Duo.PAGE)
        self.assertIn('zenQuick15', Duo.PAGE)
        self.assertIn('電腦畫面', Duo.PAGE)
        self.assertIn('id="flow128"', Duo.PAGE)
        self.assertIn('id="globalTools128"', Duo.PAGE)
        self.assertIn('id="compose"', Duo.PAGE)

    def test_scheduler15_http_list_toggle_run_and_history(self):
        scheduler15.upsert(
            'demo-quota',
            'quota_monitor',
            'ops',
            interval_s=900,
            config={'threshold_pct': 20},
        )
        status, body = self._post('/scheduler15', {'action': 'list'})
        self.assertEqual(status, 200)
        schedules = body['answer']['schedules']
        self.assertEqual(len(schedules), 1)
        self.assertEqual(schedules[0]['id'], 'demo-quota')
        self.assertTrue(schedules[0]['enabled'])

        status, body = self._post(
            '/scheduler15', {'action': 'toggle', 'id': 'demo-quota', 'enabled': False}
        )
        self.assertEqual(status, 200)
        self.assertFalse(body['answer']['schedule']['enabled'])

        with patch.object(
            scheduler15,
            '_run_quota_monitor',
            return_value={'status': 'ok', 'changed': False, 'fingerprint': 'fp1', 'summary': '額度狀態 o:40.0% · g:75.0%', 'detail': {}, 'notice_state': None},
        ):
            status, body = self._post('/scheduler15', {'action': 'run', 'id': 'demo-quota'})
            self.assertEqual(status, 200)
            self.assertEqual(body['answer']['run']['status'], 'ok')
            self.assertIn('75.0%', body['answer']['run']['summary'])

        status, body = self._post('/scheduler15', {'action': 'history', 'id': 'demo-quota', 'limit': 5})
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body['answer']['history']), 1)

    def test_scheduler15_rejects_bad_origin_and_unknown_action(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post('/scheduler15', {'action': 'list'}, origin='http://evil.example')
        self.assertEqual(ctx.exception.code, 403)

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post('/scheduler15', {'action': 'drop_table'})
        self.assertEqual(ctx.exception.code, 400)


    def test_dispatch15_backend_routing_and_quota_failover(self):
        with patch.object(Duo.usage, 'snapshot', return_value={'rows': [{'exhausted': False}]}):
            status, body = self._post('/dispatch15', {'prompt': '今天台北天氣如何', 'has_files': False})
            self.assertEqual(status, 200)
            self.assertEqual(body['answer']['route'], 'chat')
            self.assertEqual(body['answer']['prefer'], 'o')

            status, body = self._post('/dispatch15', {'prompt': '幫我寫一個爬蟲腳本並測試', 'has_files': False})
            self.assertEqual(status, 200)
            self.assertEqual(body['answer']['route'], 'agent')
            self.assertEqual(body['answer']['method'], 'assistant')

            status, body = self._post('/dispatch15', {
                'prompt': '檢查上一輪為什麼缺少預期產出檔且 passed=0，確認 final_CC_submission_2026/mpc_dagger.py 的輸出路徑、加上 SDL_VIDEODRIVER=dummy，修好後重跑驗證。',
                'has_files': False,
            })
            self.assertEqual(status, 200)
            self.assertEqual(body['answer']['route'], 'agent')
            self.assertEqual(body['answer']['method'], 'agent')

        with patch.object(Duo.usage, 'snapshot', return_value={'rows': [{'exhausted': True}]}):
            status, body = self._post('/dispatch15', {'prompt': '幫我跑實驗比較 DRQN', 'has_files': True})
            self.assertEqual(status, 200)
            self.assertEqual(body['answer']['route'], 'agent')
            self.assertEqual(body['answer']['method'], 'agent')
            self.assertEqual(body['answer']['prefer'], 'g')


    def test_tailscale_serve_host_and_origin_allowed_while_evil_rejected(self):
        ts_host = 'augustine-pc.tail9a8b.ts.net'
        req = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/',
            headers={'Host': ts_host},
            method='GET',
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)

        post_req = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/dispatch15',
            data=json.dumps({'prompt': 'hi', 'has_files': False}).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'Host': f'127.0.0.1:{self.port}',
                'X-Forwarded-Host': ts_host,
                'Origin': f'https://{ts_host}',
            },
            method='POST',
        )
        with urllib.request.urlopen(post_req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)

        evil_req = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/dispatch15',
            data=json.dumps({'prompt': 'hi', 'has_files': False}).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'Host': 'evil.example',
                'Origin': 'https://evil.example',
            },
            method='POST',
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(evil_req, timeout=10)
        self.assertEqual(ctx.exception.code, 403)


    def test_desktop_perf_gzip_etag_304_and_zero_404_assets(self):
        import gzip
        req = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/',
            headers={'Host': f'127.0.0.1:{self.port}', 'Accept-Encoding': 'gzip'},
            method='GET',
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get('Content-Encoding'), 'gzip')
            etag = resp.headers.get('ETag')
            self.assertTrue(etag)
            raw = resp.read()
            self.assertLess(len(raw), 110000)
            html = gzip.decompress(raw).decode('utf-8')
            self.assertIn('zen-back-btn15', html)
            self.assertNotIn('shell.inert=true', html)
            self.assertIn('katex.min.js" defer', html)

        req_304 = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/',
            headers={'Host': f'127.0.0.1:{self.port}', 'If-None-Match': etag},
            method='GET',
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_304, timeout=10)
        self.assertEqual(ctx.exception.code, 304)

        fav_req = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/favicon.ico',
            headers={'Host': f'127.0.0.1:{self.port}'},
            method='GET',
        )
        with urllib.request.urlopen(fav_req, timeout=10) as resp:
            self.assertEqual(resp.status, 204)

        for asset in ('/math/katex.min.css', '/math/katex.min.js'):
            a_req = urllib.request.Request(
                f'http://127.0.0.1:{self.port}{asset}',
                headers={'Host': f'127.0.0.1:{self.port}'},
                method='GET',
            )
            with urllib.request.urlopen(a_req, timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn('max-age=86400', resp.headers.get('Cache-Control', ''))



    def test_health15_priority_and_excludes_cooldown(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            old_root = Duo.studio.ROOT
            try:
                Duo.studio.ROOT = Path(td)
                Duo.agent9.init()
                with Duo.studio.db() as c:
                    c.execute(
                        "INSERT INTO agent9(id,state,due,body) VALUES (?,?,?,?)",
                        ('job-cool', 'waiting', 0, json.dumps({
                            'id': 'job-cool', 'topic': 't-cool', 'state': 'waiting',
                            'note': '模型暫時冷卻中（約 120 秒後自動重試），目前並非額度不足',
                            'events': [{'at': int(__import__('time').time() * 1000)}],
                        }, ensure_ascii=False)),
                    )
                    c.execute(
                        "INSERT INTO agent9(id,state,due,body) VALUES (?,?,?,?)",
                        ('job-blk', 'blocked', 0, json.dumps({
                            'id': 'job-blk', 'topic': 't-blk', 'state': 'blocked',
                            'note': '缺少必要設定檔',
                            'events': [{'at': int(__import__('time').time() * 1000)}],
                        }, ensure_ascii=False)),
                    )
                fake_auth = [{'provider': 'g', 'label': 'Gemini CLI (agy)', 'command': 'agy login', 'message': '請重新登入'}]
                fake_sched = [{'id': 's1', 'name': '8591監控', 'enabled': True, 'last_status': 'error'}]
                with patch.object(Duo.usage, 'auth_alerts', return_value=fake_auth), \
                     patch.object(Duo.scheduler15, 'list_schedules', return_value=fake_sched):
                    res = Duo.system_health15(force=False)
            finally:
                Duo.studio.ROOT = old_root
        self.assertTrue(res['ok'])
        self.assertEqual(res['scheduler_errors'], 1)
        kinds = [a['kind'] for a in res['alerts']]
        self.assertEqual(kinds, ['auth', 'job', 'scheduler'])
        self.assertNotIn('冷卻中', json.dumps(res['alerts'], ensure_ascii=False))
        self.assertIn('zenSystemFold15', Duo.PAGE)
        self.assertIn('health15', Duo.PAGE)

if __name__ == '__main__':
    unittest.main()
