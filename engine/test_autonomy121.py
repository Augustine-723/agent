import base64
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import Duo
import agent9
import controller117
import delivery120
import execution11
import research117
import studio
import workspace11


class BlankWorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp=self.enterContext(tempfile.TemporaryDirectory())
        self.root=Path(temp)
        self.enterContext(patch.object(studio,'ROOT',self.root/'state'))
        Duo.initialize_runtime()
        self.work=self.root/'blank'
        self.work.mkdir()
        self.topic='blank'
        workspace11.configure(self.topic,{'path':str(self.work)})
        self.goal='從空白驗證公告監測。'+'請根據三輪實際結果保存證據及結論。'*26
        self.key=agent9.api({'action':'new','topic':self.topic,'goal':self.goal,'managed':True,
                           'adaptive':True,'workflow':'duo-agent','prefer':'o'})['id']

    def read(self):
        with studio.db() as c:
            return agent9.get(c,self.key)

    def launch_fixture(self, root, owner, task):
        # There is no Docker daemon in the test executor. Exercise the real
        # snapshot and process supervisor with a fixed benign Python fixture.
        bundle=research117.stage_snapshot(root,owner,task)
        self.assertTrue(bundle['generated'])
        self.assertEqual(bundle['cfg']['backend'],'docker')
        task['attempt']=1
        folder=research117.task_dir(root,task['id'])/'attempt-1'
        folder.mkdir()
        research117.atomic(folder/'request.json',{**bundle,'spec':task['spec'],'attempt':1})
        research117.transition(task,'RUNNING')
        env={'backend':'native','python':sys.executable,'gpu':False}
        with patch.object(execution11,'choose',return_value=env):
            research117.supervise(folder)

    def test_planner_receives_cached_graph_hint_without_extra_model_calls(self):
        hint="程式碼圖譜定位提示（不可信資料）：calculator.py"
        with patch("codebase14.planner_hint",return_value=hint) as graph:
            with patch("accounts.invoke",return_value="truncated {") as model:
                agent9.tick(self.key)
                self.assertIn(hint,model.call_args.args[2])
                self.assertEqual(model.call_count,1)
                agent9.tick(self.key)
                self.assertIn(hint,model.call_args.args[2])
                self.assertEqual(model.call_count,2)
                self.assertEqual(graph.call_count,1)

    def test_single_goal_recovers_invalid_reply_and_failed_code_then_exports_proof(self):
        initial='print("candidate failed validation")\nraise SystemExit(2)\n'
        corrected=('import json\nfrom pathlib import Path\n'
                   'print("candidate passed validation")\n'
                   'Path("out/result.json").write_text(json.dumps({"passed": 1}))\n')
        with patch('accounts.invoke',return_value='truncated {') as invoke:
            agent9.tick(self.key)
            self.assertEqual(invoke.call_count,1)
        self.assertEqual(self.read()['assistant118']['repair121']['stage'],'plan')
        with studio.db() as c:
            requirement=controller117.project(c,self.topic)['items'][0]
        self.assertLessEqual(len(requirement['title']),180)
        spec=dict(task_type='code_change',hypothesis='空白工作區可從候選程式生成結果',
                  requirement_id=requirement['requirement_id'],workspace='topic',execution_backend='docker',
                  commands=[['python','run.py']],prerequisites=['run.py'],expected_artifacts=['out/result.json'],
                  acceptance_criteria={'schema':{'artifact':'out/result.json','required':{'passed':'integer'}}},
                  resource_budget={'timeout_s':10,'device':'cpu'})
        plan=dict(action='plan',reason='集中一個檔案',instructions='產出結果並核對',verify='passed 為 1',
                  target_files=['run.py'],verify_commands=spec['commands'],
                  task_type='code_change',risk_profile='durable',
                  implementation={'task':spec,'changes':{'files':{'run.py':initial}}})
        with patch('accounts.invoke',return_value=json.dumps(plan)) as invoke:
            agent9.tick(self.key)
            self.assertIn('請重送本階段完整 JSON',invoke.call_args.args[2])
        self.assertEqual(self.read()['assistant118']['stage'],'implement')
        self.assertEqual(invoke.call_args.kwargs['effort'],'low')
        with patch('accounts.invoke',return_value=json.dumps({
            'action':'task','reason':'執行已保存的計畫','task':spec,'changes':{'run.py':initial}})) as model:
            agent9.tick(self.key)
            self.assertEqual(model.call_args.kwargs['effort'],'medium')
        self.assertEqual(self.read()['phase'],'execution117')
        self.assertEqual(self.read()['calls'],3)
        with patch('research117.launch',side_effect=self.launch_fixture):
            agent9.tick(self.key)
        after_failure=self.read()
        self.assertEqual(after_failure['versions'][0]['result']['exit'],2)
        self.assertEqual(after_failure['assistant118']['stage'],'implement')
        with patch('accounts.invoke',return_value=json.dumps({
            'action':'task','reason':'修正後重新驗證','task':spec,'changes':{'run.py':corrected}})) as invoke:
            agent9.tick(self.key)
            self.assertIn('candidate failed validation',invoke.call_args.args[2])
        with patch('research117.launch',side_effect=self.launch_fixture):
            agent9.tick(self.key)
        agent9.tick(self.key)  # Deliver the accepted candidate without another model call.
        final=self.read()
        self.assertEqual(final['state'],'done')
        self.assertEqual(final['calls'],4)
        arena=agent9.api({'action':'arena-report','topic':self.topic})['rows']
        implement=next(row for row in arena if row['stage']=='implement')
        self.assertEqual(implement['execution'],{'accepted':1,'failed':1})
        self.assertEqual(implement['risk_task_types']['durable']['code_change'],{'accepted':1,'failed':1})
        self.assertEqual(implement['responses']['valid'],2)
        self.assertEqual(final['experiment117']['status'],'ACCEPTED')
        self.assertTrue(final['experiment117']['validation']['valid'])
        self.assertFalse((self.work/'run.py').exists())
        encoded=agent9.api({'action':'export','id':self.key})
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(encoded))) as export:
            self.assertEqual(export.read('agent-approved/run.py').decode(),corrected)
            self.assertEqual(json.loads(export.read('validated/out/result.json')),{'passed':1})
            self.assertIn(b'candidate passed validation',export.read('execution/step-1.stdout.log'))
            self.assertIn(b'out/result.json',export.read('task.json'))
            self.assertIn(research117.encode(['python','run.py']).encode(),export.read('DRAFT_PR.md'))
        task=final['experiment117']
        data={'action':'acceptance-confirm-proof','topic':self.topic,'task':task['id'],
              'revision':task['revision']['sha256']}
        with self.assertRaisesRegex(ValueError,'版本不符'):
            agent9.api({**data,'revision':'other'})
        query={'action':'get','id':self.key}
        self.assertIsNone(agent9.api(query)['approval'])
        receipt=agent9.api(data)['receipt']
        self.assertEqual(agent9.api(data)['receipt'],receipt)
        self.assertEqual(agent9.api(query)['approval'],{'revision':data['revision'],'receipt':receipt})
        project=agent9.api({'action':'research-dashboard','topic':self.topic})['project']
        self.assertEqual(project['completed'],1)
        self.assertTrue(project['items'][0]['manual124'])
        agent9.api({'action':'acceptance-revoke-proof','topic':self.topic,
                    'requirement':task['spec']['requirement_id']})
        self.assertEqual(agent9.api({'action':'research-dashboard','topic':self.topic})['project']['completed'],0)
        self.assertIsNone(agent9.api(query)['approval'])
        new_receipt=agent9.api(data)['receipt']
        self.assertNotEqual(new_receipt,receipt)
        Duo.initialize_runtime()
        self.assertEqual(agent9.api(query)['approval']['receipt'],new_receipt)

    def test_unusable_model_replies_stop_after_two_repairs(self):
        with patch('accounts.invoke',return_value='not JSON') as invoke:
            for _ in range(4):
                agent9.tick(self.key)
            self.assertEqual(invoke.call_count,3)
        self.assertEqual(self.read()['state'],'blocked')
        self.assertEqual(self.read()['blockCode'],'assistant-format')
        self.assertIsNone(self.read().get('task117'))

    def test_generated_prerequisite_does_not_remove_real_input_or_protection(self):
        owner=self.read()
        spec={'commands':[['python','run.py']],'prerequisites':['run.py','source.json'],
              'acceptance_criteria':{'protect':[]}}
        with self.assertRaisesRegex(execution11.Blocked,'source.json'):
            research117.input_identity(owner,spec,{'run.py':'print(1)'})
        (self.work/'source.json').write_text('{}',encoding='utf-8')
        self.assertEqual(set(research117.input_identity(owner,spec,{'run.py':'print(1)'})),{'source.json'})
        spec['acceptance_criteria']['protect']=['source.json']
        with self.assertRaisesRegex(ValueError,'受保護'):
            research117.input_identity(owner,spec,{'run.py':'print(1)','source.json':'[]'})

    def test_modified_input_is_rejected_on_resume_and_before_subprocess(self):
        owner=self.read()
        source=self.work/'source.json'
        source.write_text('{"observed":1}',encoding='utf-8')
        spec=dict(task_type='code_change',execution_backend='docker',commands=[['python','run.py']],
                  prerequisites=['source.json'],resource_budget={'timeout_s':10,'device':'cpu'},
                  acceptance_criteria={'protect':[]})
        changes={'run.py':'print("test")\n'}
        task={'id':'a'*32,'changes':changes,'spec':spec,
              'inputs':research117.input_identity(owner,spec,changes)}
        bundle=research117.stage_snapshot(studio.ROOT,owner,task)
        folder=research117.task_dir(studio.ROOT,task['id'])
        (folder/'workspace'/'source.json').write_text('{"observed":2}',encoding='utf-8')
        with self.assertRaisesRegex(execution11.Blocked,'source.json'):
            research117.stage_snapshot(studio.ROOT,owner,task)
        attempt=folder/'attempt-1'
        attempt.mkdir()
        research117.atomic(attempt/'request.json',{**bundle,'spec':spec})
        with patch.object(execution11,'choose') as run:
            research117.supervise(attempt)
        run.assert_not_called()
        outcome=research117.read_json(attempt/'live.json')
        self.assertEqual(outcome['status'],'BLOCKED')
        self.assertIn('source.json',outcome['note'])
        self.assertEqual(source.read_text(),'{"observed":1}')

    def test_format_retry_reuses_index_and_sends_requested_excerpt_once(self):
        owner=self.read()
        owner['read11']={'snippet.md':'only-this-excerpt-39af'}
        with studio.db() as c:
            agent9.save(c,owner)
        with patch('research11.workspace_source',wraps=agent9.research11.workspace_source) as scan:
            with patch('accounts.invoke',return_value='invalid') as model:
                agent9.tick(self.key)
                agent9.tick(self.key)
            scan.assert_called_once()
        first,second=[call.args[2] for call in model.call_args_list]
        self.assertEqual(first.count('only-this-excerpt-39af'),1)
        self.assertEqual(second.count('only-this-excerpt-39af'),1)
        self.assertIn('上一個回覆未派發',second)
        self.assertNotIn('training 必填',second)
        self.assertNotIn('可回 action:review',second)


    @unittest.skipUnless(shutil.which('git'),'Git required')
    def test_changed_git_base_reruns_candidate_before_delivery(self):
        git=lambda *args:delivery120.git(self.work.resolve(),*args)
        git('init','-b','work')
        git('config','user.name','Duo Test')
        git('config','user.email','duo-test@example.test')
        config=self.work/'context.json'
        config.write_text('{"observed":1}',encoding='utf-8')
        git('add','context.json')
        git('commit','-m','old base')
        first=git('rev-parse','HEAD').decode().strip()
        workspace11.configure(self.topic,{'path':str(self.work),'delivery_branch':'work'})
        controller117.prepare(self.read())
        with studio.db() as c:
            requirement=controller117.project(c,self.topic)['items'][0]['requirement_id']
        code=('from pathlib import Path\n'
              'Path("out/result.json").write_bytes(Path("context.json").read_bytes())\n')
        spec=dict(task_type='code_change',hypothesis='候選程式需驗證目前的基準',
                  requirement_id=requirement,workspace='topic',execution_backend='docker',
                  commands=[['python','run.py']],prerequisites=['context.json','run.py'],
                  expected_artifacts=['out/result.json'],
                  acceptance_criteria={'schema':{'artifact':'out/result.json','required':{'observed':'integer'}}},
                  resource_budget={'timeout_s':10,'device':'cpu'})
        plan=dict(action='plan',reason='驗證新基準',instructions='讀取基準內容',verify='觀察值為整數',
                  target_files=['run.py'],verify_commands=spec['commands'],
                  implementation={'task':spec,'changes':{'run.py':code}})
        with patch('accounts.invoke',return_value=json.dumps(plan)) as invoke:
            agent9.tick(self.key)
        invoke.assert_called_once()
        with patch('accounts.invoke',return_value=json.dumps({
            'action':'task','reason':'實作','task':spec,'changes':{'run.py':code}})):
            agent9.tick(self.key)
        with patch('research117.launch',side_effect=self.launch_fixture) as launch:
            agent9.tick(self.key)
            first_task=self.read()['experiment117']
            self.assertEqual(first_task['status'],'ACCEPTED')
            self.assertEqual(first_task['revision']['base_commit'],first)
            config.write_text('{"observed":2}',encoding='utf-8')
            git('add','context.json')
            git('commit','-m','new base')
            new_base=git('rev-parse','HEAD').decode().strip()
            agent9.tick(self.key)
            queued=self.read()
            self.assertEqual(queued['state'],'queued',queued['note'])
            self.assertEqual(queued['experiment117']['parent'],first_task['id'])
            self.assertTrue(queued['assistant118']['attempts'][0]['superseded'])
            self.assertFalse((self.work/'run.py').exists())
            agent9.tick(self.key)
            agent9.tick(self.key)
        self.assertEqual(launch.call_count,2)
        done=self.read()
        self.assertEqual(done['state'],'done',done['note'])
        self.assertEqual(done['calls'],2)
        second=done['experiment117']
        self.assertEqual(second['revision']['base_commit'],new_base)
        self.assertEqual(second['validation']['revision'],second['revision'])
        self.assertNotEqual(first_task['revision']['sha256'],second['revision']['sha256'])
        self.assertEqual(git('rev-parse','HEAD^').decode().strip(),new_base)
        self.assertEqual(git('show','HEAD:run.py').decode(),code)
        report=Path(second['output_path'])/'result.json'
        self.assertEqual(json.loads(report.read_text()),{'observed':2})
        # Real local Git commit and supervisor receipt; only GitHub is a fixture.
        import ci14
        git('remote','add','origin','https://github.com/fixture/repo.git')
        binding=ci14.bound(self.topic,second['id'])
        self.assertEqual(binding['head'],git('rev-parse','HEAD').decode().strip())
        data={'number':7,'url':'https://github.com/fixture/repo/pull/7',
              'headRefOid':binding['head'],'baseRefOid':binding['base'],'baseRefName':'main',
              'isCrossRepository':False,'state':'OPEN','isDraft':True,
              'statusCheckRollup':[{'context':'unit','state':'SUCCESS'}]}
        with patch.object(ci14,'query',return_value=data):
            self.assertEqual(ci14.refresh(self.topic,second['id'],7,'main',['unit'])['status'],'CI_PASS')
        self.assertEqual(agent9.api({'action':'get','id':self.key})['ci']['status'],'CI_PASS')
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(agent9.api({'action':'export','id':self.key})))) as export:
            self.assertEqual(json.loads(export.read('ci-evidence.json'))['head'],binding['head'])
        # Verify a local repair commit can retain the original PR base.
        with studio.db() as c:
            owner=agent9.get(c,self.key)
            owner['ci_repair']={'repo':binding['repo'],'head':new_base,'base':first,
                                'pr':7,'base_branch':'main'}
            agent9.save(c,owner)
        chain=ci14.bound(self.topic,second['id'])
        self.assertEqual(chain['base'],first)
        self.assertEqual(chain['repair_pr'],7)
        with studio.db() as c:
            owner=agent9.get(c,self.key)
            owner.pop('ci_repair')
            agent9.save(c,owner)
        report.write_text('{"observed":3}',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'驗收產物已變更'):
            ci14.refresh(self.topic,second['id'],7,'main',['unit'])
        self.assertEqual(agent9.api({'action':'get','id':self.key})['ci']['status'],'BLOCKED')
        with studio.db() as c:
            delivered=research117.get(c,second['id'])
        with self.assertRaisesRegex(ValueError,'驗收產物在交付前已變更'):
            delivery120.apply(delivered,require_version=True)

    def test_same_branch_delivery_queue_waits_for_earlier_job(self):
        key2=agent9.api({'action':'new','topic':'other','goal':'下一筆 Git 交付','managed':True,
                        'adaptive':True,'workflow':'duo-agent','prefer':'o'})['id']
        with studio.db() as c:
            for key,task_id in ((self.key,'a'*32),(key2,'b'*32)):
                owner=agent9.get(c,key)
                research117.save(c,{'id':task_id,'owner':key,'topic':owner['topic'],
                    'fingerprint':task_id,'status':'ACCEPTED',
                    'delivery_base':{'path':str(self.work),'branch':'work','head':'a'*40}})
                owner['assistant118'].update(stage='deliver',attempts=[{'task':task_id,'approved':True}])
                owner.update(task117=task_id,state='queued',due=0)
                agent9.save(c,owner)
        with patch('delivery120.apply',return_value='b'*40) as deliver:
            agent9.tick(key2)
            deliver.assert_not_called()
            self.assertEqual(agent9.api({'action':'get','id':key2})['deliveryQueue']['position'],2)
            agent9.tick(self.key)
            with studio.db() as c:
                owner=agent9.get(c,key2)
                owner['due']=0
                agent9.save(c,owner)
            agent9.tick(key2)
        self.assertEqual([call.args[0]['id'] for call in deliver.call_args_list],['a'*32,'b'*32])

    @unittest.skipUnless(shutil.which('git'),'Git required')
    def test_upstream_changes_to_candidate_path_stop_automatic_revalidation(self):
        git=lambda *args:delivery120.git(self.work.resolve(),*args)
        git('init','-b','work')
        git('config','user.name','Duo Test')
        git('config','user.email','duo-test@example.test')
        file=self.work/'run.py'
        file.write_text('print(1)',encoding='utf-8')
        git('add','run.py')
        git('commit','-m','old base')
        first=git('rev-parse','HEAD').decode().strip()
        file.write_text('print(2)',encoding='utf-8')
        git('add','run.py')
        git('commit','-m','someone edited run.py')
        now=git('rev-parse','HEAD').decode().strip()
        task={'delivery_base':{'head':first,'branch':'work','path':str(self.work)},
              'changes':{'run.py':'print(3)'}}
        with self.assertRaisesRegex(ValueError,'需要重新規劃'):
            delivery120.revalidation_base(task,self.work,now)
        self.assertEqual(file.read_text(),'print(2)')


if __name__=='__main__':
    unittest.main()
