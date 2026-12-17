import base64
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import agent9
import execution11
import studio
import takeover12
import workspace11


def decision(action, **fields):
    return json.dumps(dict(action=action, reason='檢查並實作', **fields))


class DiscussionExecution(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.enterContext(patch.object(studio, 'ROOT', self.root/'state'))
        studio.init()
        agent9.init()
        takeover12.init()
        self.enterContext(patch('agent9.cli_present', return_value=True))

    def new(self, topic='new-topic', **fields):
        return agent9.api(dict(action='new', topic=topic, goal='完成頁面並檢查',
                               managed=True, workflow='implementation',
                               handoff=dict(question='建立頁面', decision='使用響應式 HTML',
                                            references=['https://github.com/example/project?token=private']),
                               gm='gemini-test', **fields))

    def job(self, job_id):
        with studio.db() as connection:
            return agent9.get(connection, job_id)

    def tick(self, job_id):
        self.assertTrue(agent9.tick(job_id))
        return self.job(job_id)

    def test_same_topic_recovers_from_parse_error_and_executes_verified_copy(self):
        project = self.root/'project'
        project.mkdir()
        original = project/'index.html'
        original.write_text('<h1>Before</h1>\n')
        workspace11.configure('existing', dict(path=str(project), backend='native', trusted=True))
        job = self.new('existing')['id']
        planned = decision('run', entry='check.py',
                           changes={'index.html':'<h1>After</h1>\n','check.py':'print("verified")\n'})
        self.assertEqual(self.tick(job)['phase'], 'think')
        with patch('routing.choose',return_value=('g','')), patch(
                'accounts.invoke',side_effect=['{"action":','結果\n```json\n'+planned+'\n```',
                                               decision('finish',limitations='只有 DOM 驗證')]) as model:
            state = self.tick(job)
            self.assertEqual(state['state'], 'queued')
            self.assertEqual(state['events'][-1]['title'], '正在自動修正模型決策')
            self.assertEqual(self.tick(job)['phase'], 'workspace-generated')
            retry_prompt = model.call_args.args[2]
            self.assertIn('上一次決策未通過檢查', retry_prompt)
            self.assertIn('使用響應式 HTML', retry_prompt)
            self.assertIn('https://github.com/example/project', retry_prompt)
            self.assertNotIn('token=private', retry_prompt)
            with patch('execution11.choose', return_value={'backend':'docker','gpu':False}) as choose, patch(
                    'execution11.run', return_value={'exit':0,'log':'verified'}) as run:
                state = self.tick(job)
            self.assertEqual(choose.call_args.args[2]['backend'], 'docker')
            self.assertEqual(run.call_args.args[4], 'check.py')
            self.assertEqual(state['phase'],'think')
            self.assertEqual(self.tick(job)['state'],'done')
        self.assertEqual(original.read_text(), '<h1>Before</h1>\n')
        self.assertEqual((Path(state['runPath11'])/'project/index.html').read_text(), '<h1>After</h1>\n')
        archive = agent9.api(dict(action='export',id=job))
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive))) as result:
            self.assertIn('discussion.json', result.namelist())
            self.assertIn(b'+<h1>After</h1>', result.read('v1/out/duo-changes.diff'))

    def test_invalid_models_recover_twice_then_use_alternative_and_preserve_wait(self):
        job = self.new(prefer='o')['id']
        self.tick(job)
        with patch('routing.choose',side_effect=[('o',''),('o',''),(None,'等候額度')]), patch(
                'accounts.invoke',return_value='[{}]') as model:
            self.tick(job)
            self.assertEqual(self.tick(job)['prefer'],'g')
            self.assertEqual(self.tick(job)['state'],'waiting')
        self.assertEqual(model.call_count,2)
        self.assertEqual(self.job(job)['phase'],'think')

    def test_retry_bound_keeps_original_job_and_restores_context(self):
        job = self.new()['id']
        self.tick(job)
        with patch('routing.choose',return_value=('g','')), patch(
                'accounts.invoke',return_value=decision('finish')):
            for i in range(4):state = self.tick(job)
        self.assertEqual(state['blockCode'],'model-format')
        self.assertFalse(state['versions'])
        resumed = agent9.api(dict(action='continue',id=job))
        self.assertEqual(resumed['phase'],'think')
        self.assertEqual(resumed['id'],job)
        self.assertEqual(self.job(job)['handoff113']['question'],'建立頁面')

    def test_execution_failure_drives_next_decision(self):
        job = self.new()['id']
        self.tick(job)
        with patch('routing.choose',return_value=('g','')), patch(
                'accounts.invoke',return_value=decision('run',changes={'run.py':'print(123)'})):
            self.tick(job)
        with patch('execution11.choose',return_value={'backend':'docker','gpu':False}), patch(
                'execution11.run',return_value={'exit':1,'log':'AssertionError: missing output'}):
            result = self.tick(job)
        self.assertEqual(result['phase'],'think')
        self.assertEqual(result['state'],'queued')
        self.assertIn('AssertionError: missing output',agent9.prompt(result))

    def test_takeover_generated_code_probes_docker_without_changing_native_registration(self):
        project = self.root/'project'
        project.mkdir()
        (project/'run.py').write_text('print(0)')
        profile = takeover12.enroll(project,self.root/'python')
        job_id = profile['job']
        with studio.db() as connection:
            job = agent9.get(connection,job_id)
            job.update(phase='workspace-generated',files={'run.py':'print(1)'})
            agent9.save(connection,job)
        with patch('execution11.choose',side_effect=execution11.Blocked('沒有測試映像','environment')) as choose:
            result = self.tick(job_id)
        self.assertEqual(result['state'],'blocked')
        self.assertEqual(choose.call_args.args[2]['backend'],'docker')
        self.assertEqual(workspace11.options(profile['topic'])['backend'],'native')
