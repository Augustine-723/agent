import json
from pathlib import Path
import shutil
import tempfile
import sys
import time
import unittest
from unittest.mock import patch

import accounts
import agent9
import delivery120
import Duo
import research117
import studio
import workspace11


class AdaptiveWorkflowTest(unittest.TestCase):
    def setUp(self):
        temporary=self.enterContext(tempfile.TemporaryDirectory())
        self.root=Path(temporary).resolve()
        self.enterContext(patch.object(studio,'ROOT',self.root/'duo'))
        self.enterContext(patch('usage.snapshot',return_value={
            'at':time.time(),
            'o':{'rows':[{'limitId':'codex','group':'codex','window':'5 h','left':80.0,'exhausted':False}]},
            'g':{'rows':[
                {'group':'Gemini Models','bucket':'gemini-5h','window':'5h','left':80.0,'exhausted':False},
                {'group':'Claude and GPT models','bucket':'3p-5h','window':'5h','left':80.0,'exhausted':False},
            ]},
        }))
        self.enterContext(patch('accounts.agy_models',return_value=['gemini-test']))
        Duo.initialize_runtime()

    def new_job(self):
        job=agent9.api({'action':'new','topic':'project','workflow':'duo-agent','goal':'整理課業',
                        'managed':True,'adaptive':True,'prefer':'o','gm':'gemini-test'})
        return job['id']

    def state(self, key):
        return agent9.api({'action':'get','id':key})

    def test_role_routes_and_durable_queued_plan(self):
        key=self.new_job()
        plan={'action':'plan','reason':'規劃','verify':'核對','target_files':[],
              'verify_commands':[],'deliverable':'draft','instructions':'寫摘要'}
        with patch('accounts.invoke',return_value=json.dumps(plan)) as invoke:
            agent9.tick(key)
        self.assertEqual(invoke.call_args.args[1],'gpt-6.2-sol')
        self.assertEqual(invoke.call_args.kwargs['effort'],'low')
        self.assertEqual(self.state(key)['assistant']['model_route']['stage'],'plan')
        self.enterContext(patch('accounts.agy_models',return_value=['gemini-test']))
        Duo.initialize_runtime()
        self.assertEqual(self.state(key)['state'],'queued')
        with patch('accounts.invoke',return_value=json.dumps({'action':'draft','reason':'撰寫','text':'摘要'})) as invoke:
            agent9.tick(key)
        self.assertEqual(invoke.call_args.kwargs['effort'],'medium')
        self.assertEqual(self.state(key)['assistant']['stage'],'review')

    def test_account_failure_resumes_same_stage_and_uses_one_agent(self):
        key=self.new_job()
        plan={'action':'plan','reason':'文字交付','verify':'核對內容','target_files':[],
              'verify_commands':[],'deliverable':'draft','instructions':'整理一段摘要'}
        draft={'action':'draft','reason':'依據需求','text':'已整理的課業重點。'}
        review={'approved':True,'feedback':'已完成'}
        with (patch('accounts.invoke',side_effect=[accounts.Exhausted('已用盡'),
               json.dumps(plan),json.dumps(draft),json.dumps(review)]) as call,
              patch('accounts.invoke_fable') as fable):
            agent9.tick(key)
            self.assertEqual(self.state(key)['assistant']['stage'],'plan')
            for _ in range(3):
                agent9.tick(key)
            self.assertEqual([item.args[0] for item in call.call_args_list],['o','g','g','g'])
            fable.assert_not_called()
        self.assertEqual(self.state(key)['state'],'done')

    def test_plan_field_repair_preserves_previous_valid_fields(self):
        key=self.new_job()
        plan={'action':'plan','reason':'明確的工作','deliverable':'execution',
              'instructions':'僅使用標準函式庫','target_files':['run.py'],
              'verify_commands':[['python','run.py','input.json']]}
        with patch('accounts.invoke',return_value=json.dumps(plan)) as first:
            agent9.tick(key)
            self.assertIn('verify 必填',first.call_args.args[2])
            self.assertIn('1200',first.call_args.args[2])
        state=self.state(key)
        self.assertIsNone(state['assistant']['plan'])
        repair=state['assistant']['repair121']
        self.assertIn('verify',repair['problem'])
        self.assertEqual(json.loads(repair['previous_plan'])['verify_commands'],plan['verify_commands'])
        corrected={**plan,'verify':['檢查輸出','確認資料未覆寫']}
        with patch('accounts.invoke',return_value=json.dumps(corrected)) as second:
            agent9.tick(key)
            self.assertIn('前一次已解析的規劃',second.call_args.args[2])
            self.assertIn('input.json',second.call_args.args[2])
        state=self.state(key)
        self.assertEqual(state['assistant']['stage'],'implement')
        self.assertEqual(state['assistant']['plan']['verify'],'檢查輸出\n確認資料未覆寫')
        self.assertNotIn('repair121',state['assistant'])

    def test_plan_verify_length_is_explicit_and_not_truncated(self):
        import agent118
        self.assertEqual(agent118.plan_text({'verify':'a'*400},'verify',agent118.PLAN_VERIFY_MAX,
                                           allow_list=True),'a'*400)
        for value in ('a'*1201,{'wrong':'format'},[],['ok',3],None):
            with self.assertRaisesRegex(ValueError,'verify'):
                agent118.plan_text({'verify':value},'verify',agent118.PLAN_VERIFY_MAX,allow_list=True)
        with self.assertRaisesRegex(ValueError,'instructions'):
            agent118.plan_text({},'instructions',agent118.PLAN_INSTRUCTIONS_MAX,allow_list=True)

    def test_private_timeout_is_not_quota_and_preserves_plan(self):
        workspace11.configure('project',{'model_scope':'o'})
        key=self.new_job()
        with patch('accounts.invoke',side_effect=accounts.ModelTimeout('回覆',300)) as call:
            agent9.tick(key)
            agent9.tick(key)
            call.assert_called_once()
        state=self.state(key)
        self.assertEqual(state['state'],'blocked')
        self.assertEqual(state['blockCode'],'model-timeout')
        self.assertEqual(state['assistant']['stage'],'plan')
        self.assertEqual(state['assistant']['model_route']['status'],'timeout')
        self.assertGreater(state['assistant']['model_route']['prompt_bytes'],0)
        self.assertGreaterEqual(state['assistant']['model_route']['elapsed_s'],0)
        plan={'action':'plan','reason':'規劃','verify':'核對','target_files':[],
              'verify_commands':[],'deliverable':'draft','instructions':'整理'}
        agent9.api({'action':'continue','id':key})
        with patch('accounts.invoke',return_value=json.dumps(plan)) as call:
            agent9.tick(key)
            call.assert_called_once()
        self.assertEqual(self.state(key)['assistant']['stage'],'implement')

    def test_private_topic_pauses_without_sending_material_to_other_models(self):
        workspace11.configure('project',{'model_scope':'g'})
        key=self.new_job()
        with (patch('accounts.invoke',side_effect=accounts.Exhausted('已用盡')) as call,
              patch('accounts.invoke_fable') as fable):
            agent9.tick(key)
            agent9.tick(key)
            call.assert_called_once()
            self.assertEqual(call.call_args.args[0],'g')
            fable.assert_not_called()
        self.assertEqual(self.state(key)['state'],'paused')
        self.assertEqual(self.state(key)['assistant']['stage'],'plan')

    def test_existing_local_smoke_test_finishes_without_a_second_reviewer(self):
        import controller117

        root=self.root/'project'
        root.mkdir()
        (root/'run.py').write_text("from pathlib import Path\nPath('out/check.json').write_text('{\"passed\":1}')\n",
                                   encoding='utf-8')
        workspace11.configure('project',{'path':str(root),'backend':'native','trusted':True,'python':sys.executable})
        key=self.new_job()
        plan=dict(action='plan',reason='實際執行既有檢查',verify='留下檢查結果',target_files=[],
                  verify_commands=[['python','run.py']],instructions='結構化本機驗證')
        with patch('accounts.invoke',return_value=json.dumps(plan)):
            agent9.tick(key)
        with studio.db() as connection:
            requirement=controller117.project(connection,'project')['items'][0]['requirement_id']
        spec=dict(task_type='smoke_test',hypothesis='現有入口可寫入檢查結果',workspace='topic',
                  requirement_id=requirement,execution_backend='native',prerequisites=['run.py'],
                  commands=plan['verify_commands'],expected_artifacts=['out/check.json'],
                  conditions={}, resource_budget={'timeout_s':30,'device':'cpu'},
                  acceptance_criteria={'schema':{'artifact':'out/check.json','required':{'passed':'integer'}}})
        with patch('accounts.invoke',return_value=json.dumps({'action':'task','reason':'執行驗證','task':spec})):
            agent9.tick(key)
        deadline=time.monotonic()+12
        with patch('accounts.invoke_fable') as fable:
            while self.state(key)['state']=='queued' and time.monotonic()<deadline:
                agent9.tick(key)
                time.sleep(.10)
            fable.assert_not_called()
        result=self.state(key)
        self.assertEqual(result['state'],'done',result['note'])
        self.assertEqual(result['experiment']['status'],'ACCEPTED')

    @unittest.skipUnless(shutil.which('git'),'Git required')
    def test_verified_changes_deliver_to_the_authorized_branch_and_resume_safely(self):
        root=self.root/'project'
        root.mkdir()
        git=lambda *args:delivery120.git(root,*args)
        git('init','-b','work')
        git('config','user.name','Duo Test')
        git('config','user.email','duo-test@example.test')
        (root/'app.py').write_text('print(1)\n',encoding='utf-8')
        git('add','app.py')
        git('commit','-m','original')
        cfg=workspace11.configure('project',{'path':str(root),'delivery_branch':'work'})
        key=self.new_job()
        task={'id':'a'*32,'topic':'project','owner':key,'spec':{'task_type':'code_change'},
              'status':'ACCEPTED','changes':{'app.py':'print(2)\n'}}
        work=research117.task_dir(studio.ROOT,task['id'])/'workspace'
        work.mkdir(parents=True)
        (work/'app.py').write_text('print(2)\n',encoding='utf-8')
        delivery120.capture(task,cfg,root)
        (root/'app.py').write_text('print(3)\n',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'未提交'):
            delivery120.apply(task)
        self.assertEqual((root/'app.py').read_text(),'print(3)\n')
        git('restore','app.py')
        (work/'app.py').write_text('print(4)\n',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'變更不同'):
            delivery120.apply(task)
        (work/'app.py').write_text('print(2)\n',encoding='utf-8')
        commit=delivery120.apply(task)
        self.assertEqual(delivery120.apply(task),commit)
        self.assertEqual(git('show','HEAD:app.py'),b'print(2)\n')
        self.assertEqual(git('show','HEAD^:app.py'),b'print(1)\n')
        self.assertEqual(git('status','--porcelain'),b'')


if __name__=='__main__':
    unittest.main()
