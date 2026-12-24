import json
import tempfile
import threading
import urllib.error
import urllib.request
import unittest
from pathlib import Path
from unittest.mock import patch

import Duo
import agent9
import chat114
import studio
import sync114
import takeover12
import workspace11


def conversation(title='共享主題', rows=None):
    return {'title': title, 'rows': rows or [], 'previous': ''}


class SharedTopicsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, 'ROOT', self.root/'state'))
        Duo.initialize_runtime()

    def write(self, key, body, revision=0, legacy=False, client=chat114.api):
        return client(dict(action='write', id=key, body=body, revision=revision, legacy=legacy))

    def sync(self, topic=None, known=None, client=chat114.api):
        return client(dict(action='sync', topic=topic, known=known or {}))

    def test_migration_reuses_original_topic_and_associated_workspace(self):
        project = self.root/'project'
        project.mkdir()
        workspace11.configure('original', {'path': str(project)})
        task = agent9.api(dict(action='new',topic='original',mode='agent',managed=True,
                               goal='配對驗證',workflow='general'))
        sync114.init()
        self.assertTrue(self.sync()['changes'][0]['recovered'])
        old = conversation('曾經的研究',[['研究問題','請保留這一則','s']])
        imported = self.write('original',old,legacy=True)
        self.assertFalse(imported['record']['recovered'])
        self.assertEqual(imported['record']['body']['title'],'曾經的研究')
        self.assertEqual(self.write('original',old,legacy=True)['record'],imported['record'])
        self.assertEqual(agent9.api(dict(action='list',topic='original'))[0]['id'],task['id'])
        self.assertEqual(workspace11.options('original')['path'],str(project))

    def test_divergent_legacy_and_stale_save_keep_both_versions(self):
        first = conversation(rows=[['研究問題','第一台的內容','s']])
        second = conversation(rows=[['研究問題','第二台的內容','s']])
        self.write('topic',first,legacy=True)
        conflict = self.write('topic',second,legacy=True)
        self.assertEqual(conflict['record']['body']['rows'],first['rows'])
        self.assertEqual(conflict['copy']['body']['rows'],second['rows'])
        again = self.write('topic',second,legacy=True)
        self.assertEqual(conflict['copy']['id'],again['copy']['id'])
        changed = self.sync(known={'topic':1})['changes']
        self.assertEqual([item['id'] for item in changed],[conflict['copy']['id']])
        stale = self.write('topic',None,revision=0)
        self.assertTrue(stale['conflict'])
        self.assertIsNotNone(stale['record']['body'])

    def test_migration_does_not_resurrect_deleted_topics_or_create_empty_duplicates(self):
        data = conversation('研究筆記 01')
        self.assertFalse(self.write('browser-default',data,legacy=True)['record']['revision'])
        self.write('topic',conversation(),legacy=True)
        self.write('topic',None,revision=1)
        old = self.write('topic',data,legacy=True)
        self.assertIsNone(old['record']['body'])
        self.assertEqual(old['record']['revision'],2)
        self.assertFalse(self.sync(known={'topic':2})['changes'])

    def test_server_preserves_preset_and_lists_it_without_browser_storage(self):
        info = takeover12.enroll()
        sync114.init()
        first = self.sync()['changes'][0]
        self.assertEqual(first['id'],info['topic'])
        self.assertEqual(first['body']['title'],'Intersection DRQN + R2D2')
        self.assertEqual(agent9.api(dict(action='list',topic=first['id']))[0]['id'],info['job'])

    def test_same_origin_enforced_and_other_client_can_take_over_live_reply(self):
        gate = threading.Event()
        emitted = threading.Event()
        finished = []
        thread = None
        with Duo.ThreadingHTTPServer(('127.0.0.1',0), Duo.Handler) as server:
            previous_host = getattr(Duo,'host',None)
            Duo.host = f'127.0.0.1:{server.server_port}'
            url = 'http://'+Duo.host
            http_thread = threading.Thread(target=server.serve_forever,daemon=True)
            http_thread.start()

            def post(payload, origin=url):
                request = urllib.request.Request(url+'/chat114',data=json.dumps(payload).encode(),
                    headers={'Content-Type':'application/json','Origin':origin})
                with urllib.request.urlopen(request,timeout=5) as response:
                    return json.load(response)['answer']

            def reply(provider, model, prompt, emit):
                emit({'delta':'已開始檢查'})
                emitted.set()
                if not gate.wait(5):
                    raise RuntimeError('Fixture not released')
                return '已完成驗證'

            try:
                first = self.write('shared',conversation(), client=post)['record']
                with self.assertRaises(urllib.error.HTTPError) as err:
                    post(dict(action='sync'),origin='http://other.invalid')
                self.assertEqual(err.exception.code,403)
                payload = dict(action='submit',topic='shared',id='client-request',question='檢查這個測試',
                               models={'g':'gemini-test'},judge='g')
                job = post(payload)
                del first
                self.assertEqual(job['state'],'queued')
                with patch('accounts.invoke',side_effect=reply) as inference:
                    thread = threading.Thread(target=lambda:finished.append(chat114.tick()),daemon=True)
                    thread.start()
                    self.assertTrue(emitted.wait(5))
                    # A fresh HTTP client supplies no browser cache and takes over after submit returned.
                    new_client = self.sync('shared',client=post)
                    self.assertEqual(new_client['chat']['state'],'running')
                    self.assertEqual(new_client['chat']['preview'],'已開始檢查')
                    self.assertEqual(new_client['active'],['shared'])
                    self.assertEqual(post(payload)['id'],job['id'])
                    gate.set()
                    thread.join(5)
                    result = self.sync('shared',client=post)
                    self.assertEqual(result['chat']['state'],'done')
                    body = result['changes'][0]['body']
                    self.assertEqual(len(body['rows']),2)
                    self.assertEqual(body['previous'],'已完成驗證')
                    self.assertEqual(finished,[True])
                    inference.assert_called_once()
            finally:
                gate.set()
                if thread:
                    thread.join(5)
                server.shutdown()
                http_thread.join()
                Duo.host = previous_host

    def test_cancel_from_other_session_keeps_question(self):
        self.write('topic',conversation())
        chat114.api(dict(action='submit',id='test',topic='topic',question='保留問題',models={}))
        self.assertEqual(chat114.api(dict(action='stop',id='test',topic='topic'))['state'],'stopped')
        self.assertFalse(chat114.tick())
        self.assertEqual(self.sync('topic')['changes'][0]['body']['rows'][0][1],'保留問題')

    def test_read_only_inspection_routes_to_projectless_runtime_task(self):
        with patch('runtime19.submit', return_value='task-123') as runtime_submit:
            result = chat114.api(dict(action='submit', id='inspection-1', topic='unused-topic',
                                      question='Check system health'))
        self.assertEqual(result, {'task_id': 'task-123'})
        runtime_submit.assert_called_once_with(
            None, 'Check system health', request_id='inspection-1',
            system_inspection=True, allow_readonly_tools=True, conversation_id='unused-topic')
        with studio.db() as c:
            self.assertIsNone(chat114.last(c, 'unused-topic'))

    def test_ordinary_chat_stays_on_chat114_without_runtime_dispatch(self):
        self.write('ordinary-topic', conversation())
        with patch('runtime19.submit') as runtime_submit:
            result = chat114.api(dict(action='submit', id='ordinary-1', topic='ordinary-topic',
                                      question='請解釋這個結果', models={}))
        self.assertEqual(result['id'], 'ordinary-1')
        self.assertEqual(result['state'], 'queued')
        runtime_submit.assert_not_called()

    def test_old_running_discussion_is_interrupted_instead_of_double_submitted_on_restart(self):
        self.write('topic',conversation())
        chat114.api(dict(action='submit',id='test',topic='topic',question='保留問題',models={}))
        with studio.db() as c:
            job=chat114.last(c,'topic')
            job['state']='running'
            chat114.save(c,job)
        Duo.initialize_runtime()
        self.assertEqual(self.sync('topic')['chat']['state'],'interrupted')
        self.assertFalse(chat114.tick())
