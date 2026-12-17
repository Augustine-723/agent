import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import Duo
import agent9
import controller117
import migrate117
import project116
import research117 as engine
import routing
import studio
import takeover12
import workspace11


class ExecutionResearch(unittest.TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dbroot=self.base/'studio'
        self.work=self.base/'project'
        self.work.mkdir()
        self.enterContext(patch.object(studio,'ROOT',self.dbroot))
        Duo.initialize_runtime()

    def new(self,topic='generic',**config):
        workspace11.configure(topic, {'path':str(self.work),'backend':'native','trusted':True,
                                      'python':sys.executable, **config})
        job=agent9.api(dict(action='new',managed=True,execution117=True,workflow='general',topic=topic,
                            goal='完成可重現的研究驗收',gm='gemini-test',prefer='o'))
        with studio.db() as c:
            owner=agent9.get(c,job['id'])
        controller117.prepare(owner)
        with studio.db() as c:
            requirement=controller117.project(c,topic)['items'][-1]['requirement_id']
        return owner,requirement

    def spec(self,requirement,**overrides):
        return dict(task_type='unit_test',hypothesis='可由可重現的樣本確認任務行為',
                    requirement_id=requirement,workspace='topic',execution_backend='native',
                    commands=[['python','run.py']],expected_artifacts=['out/result.json'],
                    acceptance_criteria={'schema':{'artifact':'out/result.json','required':{'passed':'integer'}}},
                    resource_budget={'device':'cpu','timeout_s':30}) | overrides

    def register(self,owner,spec):
        controller117.register(owner,{'reason':'執行並收集證據','task':spec},'o')
        with studio.db() as c:
            agent9.save(c,owner)
        return owner['task117']

    def status(self,task):
        with studio.db() as c:
            return engine.get(c,task)

    def drive(self,owner,task):
        stop=time.monotonic()+14
        while time.monotonic()<stop:
            agent9.tick(owner['id'])
            state=self.status(task)
            if state['status'] in ('ACCEPTED','FAILED','BLOCKED','PAUSED'):
                return state
            time.sleep(.1)
        self.fail(f"task did not finish: {self.status(task)}")

    def script(self,filename,source):
        dest=self.work/filename
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(source,encoding='utf-8')
        return dest

    def test_restart_recovers_failed_result_before_owner_commit(self):
        self.script('run.py', "print('real failure')\nraise SystemExit(2)")
        owner,req=self.new()
        task_id=self.register(owner,self.spec(req))
        # Launch a genuine subprocess, then simulate the narrow crash window
        # after the execution table is updated but before agent9.save.
        with patch('routing.choose',return_value=('o','')):
            with studio.db() as c:
                task=engine.get(c,task_id)
                engine.launch(studio.ROOT,owner,task)
                engine.save(c,task)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                _,live=controller117.journal(self.status(task_id))
                if live.get('status')=='FAILED':
                    break
                time.sleep(.05)
            self.assertEqual(live.get('status'),'FAILED')
            with studio.db() as c:
                owner=agent9.get(c,owner['id'])
                owner.update(state='busy')
                agent9.save(c,owner)
            controller117.poll(owner)
            self.assertEqual(self.status(task_id)['status'],'FAILED')
            Duo.initialize_runtime()
            with patch.object(engine,'launch') as launch:
                agent9.tick(owner['id'])
                launch.assert_not_called()
        with studio.db() as c:
            recovered=agent9.get(c,owner['id'])
            self.assertEqual([row[0] for row in c.execute('SELECT count FROM failures117')],[1])
        self.assertEqual(len(recovered['versions']),1)
        self.assertEqual(recovered['versions'][0]['result']['exit'],2)
        self.assertEqual(self.status(task_id)['attempt'],1)

    def test_restart_adopts_running_process_without_second_launch(self):
        self.script('run.py', "import time\nfrom pathlib import Path\n"
                    "Path('out/started.txt').write_text('started')\n"
                    "time.sleep(1.5)\nPath('out/result.json').write_text('{\"passed\":1}')")
        owner,req=self.new()
        task_id=self.register(owner,self.spec(req))
        with studio.db() as c:
            task=engine.get(c,task_id)
            engine.launch(studio.ROOT,owner,task)
            engine.save(c,task)
        marker=engine.task_dir(studio.ROOT,task_id)/'workspace'/'out'/'started.txt'
        deadline=time.monotonic()+8
        while not marker.is_file() and time.monotonic()<deadline:
            time.sleep(.02)
        self.assertTrue(marker.is_file())
        self.assertEqual(controller117.journal(self.status(task_id))[1]['status'],'RUNNING')
        Duo.initialize_runtime()
        with patch('routing.choose',return_value=('o','')),patch.object(engine,'launch') as launch:
            result=self.drive(owner,task_id)
            launch.assert_not_called()
        self.assertEqual(result['status'],'ACCEPTED')
        self.assertEqual(result['attempt'],1)
        with studio.db() as c:
            recovered=agent9.get(c,owner['id'])
        self.assertEqual(len(recovered['versions']),1)

    def test_spawn_failure_receipt_matches_blocked_state(self):
        self.script('run.py', "print('not launched')")
        owner,req=self.new()
        task_id=self.register(owner,self.spec(req))
        with patch('routing.choose',return_value=('o','')),patch('research117.subprocess.Popen',side_effect=OSError('fixture spawn failure')):
            agent9.tick(owner['id'])
        task=self.status(task_id)
        self.assertEqual(task['status'],'BLOCKED')
        _,live=controller117.journal(task)
        self.assertEqual(live['status'],'BLOCKED')
        self.assertIn('fixture spawn failure',live['note'])
        self.assertNotIn('program',live)

    def test_standard_json_schema_reaches_real_executor_after_format_retry(self):
        self.script('run.py', "from pathlib import Path\nPath('out/result.json').write_text('{\\\"passed\\\":1}')")
        owner,req=self.new()
        owner['phase']='think'
        with studio.db() as c:
            agent9.save(c,owner)
        schema={'artifact':'out/result.json','required':['passed']}
        spec=self.spec(req,acceptance_criteria={'schema':schema})
        invalid=json.dumps({'action':'task','reason':'test','task':spec})
        corrected=json.dumps({'action':'task','reason':'test','task':{
            **spec,'acceptance_criteria':{'schema':{
                **schema,'type':'object','properties':{'passed':{'type':'integer'}}}}}})
        with patch('routing.choose',return_value=('o','')), patch('accounts.invoke',side_effect=[invalid,corrected]) as call:
            agent9.tick(owner['id'])
            state=agent9.api({'action':'get','id':owner['id']})
            self.assertIn('任務驗證失敗',state['decisionError'])
            self.assertIn('schema.required',state['decisionError'])
            self.assertIsNone(state['experiment'])
            agent9.tick(owner['id'])
            self.assertIn('schema.artifact',call.call_args.args[2])
        state=agent9.api({'action':'get','id':owner['id']})
        self.assertIsNone(state['decisionError'])
        ended=self.drive(owner,state['experiment']['id'])
        self.assertEqual(ended['status'],'ACCEPTED',ended.get('note'))
        self.assertTrue(ended['validation']['checks']['schema'])

    def test_invalid_schema_is_rejected_instead_of_discarded(self):
        for required in ({'passed':{'type':'integer'}},['passed']):
            with self.subTest(required=required), self.assertRaisesRegex(ValueError,'schema.required'):
                engine.criteria({'schema':{'artifact':'out/result.json','required':required}})
        standard={'required':['passed'],'properties':{'passed':{'type':'integer','minimum':10}}}
        with self.assertRaisesRegex(ValueError,'schema.properties'):
            engine.criteria({'schema':{'artifact':'out/result.json',**standard}})

    def test_old_execution_proofs_remain_useful_without_model_review(self):
        owner,_=self.new()
        def version(checks, **fields):
            proof={'checks':checks, 'valid':all(checks.values()),**fields}
            return {'result':{'exit':0,'files':{
                'execution-evidence.json':json.dumps({'task':'example','validation':proof})}}}
        owner['versions']=[version({'processes':True,'pairing':False,'training_lineage':False,'metric':False}),
                           version({'processes':True,'artifacts':True})]
        owner['history']=[{'version':1,'exit':0,'kind':'training'},{'version':2,'exit':0,'kind':'smoke_test'}]
        review={'stage':'diagnose','consecutive':4}
        agent9.finish_project_review(owner,'', 'o',{},review)
        self.assertFalse(owner.get('projectPause'))
        agent9.finish_project_review(owner,'{}','g',{},review)
        self.assertEqual(owner['state'],'paused')
        state=agent9.view(owner)
        self.assertIn('第 1 次驗證',state['note'])
        self.assertIn('核對兩組 seeds',state['progress']['next'])
        self.assertIn('配對條件未通過',state['progress']['previous'][0]['finding'])
        self.assertIn('已通過本輪的程序與產出檢查',state['progress']['latest']['finding'])

        owner['versions'].append(version({'processes':True,'pairing':True},
                                         paired={'baseline_success':7,'candidate_success':9,'count':16}))
        state=agent9.view(owner)
        self.assertIn('基準成功 7/16，候選成功 9/16',state['progress']['latest']['finding'])
        self.assertEqual('',state['progress']['next'])

    def test_research_brief_keeps_paired_result_when_a_later_smoke_test_passes(self):
        owner,_=self.new()
        proof={'valid':True,'checks':{'pairing':True},
               'paired':{'baseline_success':7,'candidate_success':10,'count':16,
                         'candidate_only':5,'baseline_only':2}}
        smoke={'valid':True,'checks':{'processes':True}}
        owner['versions']=[{'result':{'exit':0,'files':{
            'execution-evidence.json':json.dumps({'validation':facts})}}} for facts in (proof,smoke)]
        owner['history']=[{'version':1,'exit':0,'kind':'paired_comparison'},
                          {'version':2,'exit':0,'kind':'smoke_test'}]
        state=agent9.view(owner)
        brief=state['progress']['decision']
        self.assertIn('+18.75 個百分點',brief['verdict'])
        self.assertIn('第 2 次沒有可用的新配對結果',brief['limits'])
        self.assertEqual(brief['pair']['gains'],5)
        self.assertEqual(brief['pair']['losses'],2)
        self.assertEqual(state['progress']['latest']['run'],2)
        proof['checks']['pairing']=False
        owner['versions'][0]['result']['files']['execution-evidence.json']=json.dumps({'validation':proof})
        self.assertIsNone(agent9.view(owner)['progress']['decision'])

    def test_structured_review_summary_is_read_but_task_draft_is_not_executed(self):
        owner,_=self.new()
        owner.update(phase='project-review')
        checkpoint={'stage':'diagnose','consecutive':4}
        query=controller117.prompt(owner,review_stage='diagnose')
        self.assertNotIn('"action":"task"',query)
        self.assertNotIn('"action":"task"',controller117.prompt(owner,review_stage='decide'))
        agent9.finish_project_review(owner,'{"action":"task","reason":"草稿"}','o',{},checkpoint)
        self.assertEqual(checkpoint['stage'],'diagnose')
        agent9.finish_project_review(owner,'{"summary":"應先確認兩組模型的初始權重相同"}','o',{},checkpoint)
        self.assertEqual(checkpoint['stage'],'challenge')
        self.assertEqual(checkpoint['diagnosis'],'應先確認兩組模型的初始權重相同')
        self.assertNotIn('task117',owner)

    def test_duo_agent_keeps_question_and_finishes_with_real_execution_and_review(self):
        self.script('run.py', "from pathlib import Path\nPath('out/result.json').write_text('{\\\"passed\\\":1}')")
        topic='assistant'
        workspace11.configure(topic,{'path':str(self.work),'backend':'native','trusted':True,'python':sys.executable})
        job=agent9.api({'action':'new','topic':topic,'goal':'核對既有入口','managed':True,
                        'workflow':'duo-agent','gm':'gemini-test'})
        key=job['id']
        def get():
            return agent9.api({'action':'get','id':key})
        question={'action':'clarify','reason':'決定測試範圍','question':'只驗證入口嗎？','recommendation':'只驗證入口'}
        plan={'action':'plan','reason':'以現有檔案做小測試','instructions':'執行核對',
              'verify':'passed 為 1','target_files':[],'verify_commands':[['python','run.py']]}
        with patch('accounts.invoke',return_value='已找到既有入口') as gemini:
            agent9.tick(key)
            gemini.assert_called_once()
            self.assertEqual(gemini.call_args.args[0],'g')
        final_review={'approved':True,'feedback':'本地輸出符合條件'}
        with patch('accounts.invoke_fable',side_effect=map(json.dumps,[question,plan,final_review])):
            agent9.tick(key)
            self.assertEqual(get()['state'],'waiting_user')
            self.assertFalse(agent9.tick(key))
            Duo.initialize_runtime()
            pending=get()['assistant']['question']
            self.assertEqual(pending['text'],question['question'])
            agent9.api({'action':'answer','id':key,'question_id':pending['id'],'answer':'同意建議'})
            agent9.tick(key)
            self.assertEqual(get()['assistant']['plan']['verify'],plan['verify'])
            with studio.db() as c:
                record=agent9.get(c,key)
                req=controller117.project(c,topic)['items'][0]['requirement_id']
            spec=self.spec(req)
            with patch('accounts.invoke',return_value=json.dumps({
                    'action':'task','reason':'執行核對','task':spec})) as codex:
                agent9.tick(key)
                codex.assert_called_once()
                self.assertEqual(codex.call_args.args[0],'o')
            task=get()['experiment']['id']
            ended=self.drive(record,task)
            self.assertEqual(ended['status'],'ACCEPTED',ended.get('note'))
            self.assertEqual(get()['assistant']['stage'],'review')
            agent9.tick(key)
        self.assertEqual(get()['state'],'done')
        self.assertTrue(get()['assistant']['attempts'][0]['approved'])

    def test_agent_enforces_planned_file_scope_and_commands(self):
        import agent118

        record={'assistant118':agent118.start()}
        record['assistant118'].update(stage='implement',plan={
            'target_files':['run.py'],'verify_commands':[['python','run.py']]})
        with self.assertRaisesRegex(ValueError,'超出'):
            agent118.check_task(record,{'commands':[['python','run.py']]},{'elsewhere.py':'print(1)'})
        with self.assertRaisesRegex(ValueError,'verify_commands'):
            agent118.check_task(record,{'commands':[['python','other.py']]},{})
        agent118.check_task(record,{'commands':[['python','run.py']]},{'run.py':'print(1)'})

    def test_review_needs_local_acceptance_and_stops_after_three_attempts(self):
        import agent118

        record={'assistant118':agent118.start()}
        for _ in range(3):
            record['assistant118']['attempts'].append({'passed':False})
            agent118.review(record,'{"approved":true,"feedback":"核對輸出"}')
        self.assertEqual(record['state'],'blocked')
        self.assertFalse(record['assistant118']['attempts'][-1]['approved'])
        self.assertEqual(record['assistant118']['stage'],'exhausted')

    def test_pairing_uses_rate_for_a_95_percent_gate(self):
        self.script('run.py', """from pathlib import Path
import json
group={'seeds':list(range(8)),'success':[True]*3+[False]*5,'evaluation':{'split':'dev'}}
Path('out/result.json').write_text(json.dumps({'baseline':group,'candidate':group}))
""")
        owner,req=self.new()
        rules={'pairing':{'artifact':'out/result.json'},
               'metric':{'artifact':'out/result.json','key':'candidate_success','op':'>=','value':.95}}
        spec=self.spec(req,task_type='paired_comparison',conditions={'seeds':list(range(8))},
                       acceptance_criteria=rules)
        with self.assertRaisesRegex(ValueError,'局數門檻須為整數'):
            self.register(owner,spec)
        rules['metric']['key']='candidate_success_rate'
        ended=self.drive(owner,self.register(owner,spec))
        self.assertEqual(ended['status'],'FAILED')
        proof=ended['validation']
        self.assertTrue(proof['checks']['pairing'])
        self.assertFalse(proof['checks']['metric'])
        self.assertEqual(proof['metric']['actual'],.375)

    def test_real_code_test_builds_evidence_and_formal_requires_pinned_contract(self):
        script=self.script('run.py','''from pathlib import Path
import json, sys, unittest
class Check(unittest.TestCase):
    def test_addition(self):
        self.assertEqual(2 + 2, 4)
result=unittest.TextTestRunner(stream=sys.stderr).run(unittest.defaultTestLoader.loadTestsFromTestCase(Check))
assert result.wasSuccessful()
print('test runner finished')
Path('out/result.json').write_text(json.dumps({'passed':result.testsRun}))
''')
        owner,req=self.new()
        rule={'schema':{'artifact':'out/result.json','required':{'passed':'integer'}},
              'metric':{'artifact':'out/result.json','key':'passed','op':'==','value':1},'protect':['run.py']}
        spec=self.spec(req,task_type='independent_acceptance',acceptance_criteria=rule)
        task=self.register(owner,spec)
        accepted=self.drive(owner,task)
        self.assertEqual(accepted['status'],'ACCEPTED',accepted.get('note'))
        self.assertTrue(accepted['validation']['checks']['originals_unchanged'])
        self.assertEqual(accepted['validation']['metric']['actual'],1)
        run,live=controller117.journal(accepted)
        self.assertGreater(live['steps'][0]['pid'],0)
        self.assertLess(live['steps'][0]['started_at'],live['steps'][0]['ended_at'])
        self.assertEqual(live['steps'][0]['exit'],0)
        self.assertIn('test runner finished',(run/'step-1.stdout.log').read_text())
        self.assertIn('Ran 1 test',(run/'step-1.stderr.log').read_text())
        with studio.db() as c:
            self.assertEqual(controller117.project(c,'generic')['completed'],0)
        contract={'commands':spec['commands'],'conditions':{},'criteria':rule,
                  'evaluator_sha256':{'run.py':engine.path_hash(script)}}
        settings={'weights':{'generic':{req:3}},'contracts':{'generic':{req:contract}}}
        (self.dbroot/'execution117.json').write_text(json.dumps(settings))
        with studio.db() as c:
            self.assertTrue(controller117.apply_formal(c,accepted))
            self.assertEqual(controller117.project(c,'generic')['weight_completed'],3)

    def test_real_training_survives_service_initialization_then_feeds_a_second_task(self):
        baseline=self.script('base.json','{"w":0.0}')
        digest=engine.path_hash(baseline)
        self.script('train.py','''import hashlib, json, random, time
from pathlib import Path
base=Path('base.json').read_bytes()
weight=json.loads(base)['w']
random.seed(7)
for step in range(3):
    value=random.choice([1.,2.,3.])
    weight = weight - .2 * (weight*value - value) * value
    print('DUO_PROGRESS='+json.dumps({'metric':'steps','current':step+1,'total':3}),flush=True)
    time.sleep(.8)
checkpoint=json.dumps({'w':weight}).encode()
Path('out/model.json').write_bytes(checkpoint)
Path('out/train.json').write_text(json.dumps({'steps':3,'seeds':[7],
  'base_sha256':hashlib.sha256(base).hexdigest(),'checkpoint_sha256':hashlib.sha256(checkpoint).hexdigest()}))
''')
        self.script('load.py','''import json, hashlib
from pathlib import Path
model=Path('out/model.json').read_bytes()
assert json.loads(model)['w'] != 0
Path('out/load.json').write_text(json.dumps({'loaded':True,'sha256':hashlib.sha256(model).hexdigest()}))
''')
        self.script('run.py','''import json
from pathlib import Path
assert json.loads(Path('prior/model.json').read_bytes())['w'] != 0
Path('out/result.json').write_text('{"passed":1}')
''')
        owner,req=self.new()
        spec=self.spec(req,task_type='training',prerequisites=['base.json'],
                       commands=[['python','train.py'],['python','load.py']],conditions={'seeds':[7]},
                       expected_artifacts=['out/model.json','out/load.json','out/train.json'],
                       acceptance_criteria={'training':{'artifact':'out/train.json','model':'out/model.json'},
                                            'model_load':{'artifact':'out/load.json','model':'out/model.json'},
                                            'protect':['base.json']})
        ident=self.register(owner,spec)
        agent9.tick(owner['id'])
        saved=self.status(ident)
        self.assertEqual(saved['status'],'RUNNING',saved.get('note'))
        first_supervisor=saved['supervisor_pid']
        Duo.initialize_runtime()
        final=self.drive(owner,ident)
        self.assertEqual(final['status'],'ACCEPTED',final.get('note'))
        self.assertEqual(final['attempt'],1)
        self.assertEqual(final['supervisor_pid'],first_supervisor)
        self.assertEqual(final['live']['experiment'],{'metric':'steps','current':3,'total':3})
        self.assertEqual(engine.path_hash(baseline),digest)
        with studio.db() as c:
            owner=agent9.get(c,owner['id'])
        with self.assertRaisesRegex(ValueError,'已登記'):
            self.register(owner,spec)
        can_read=self.spec(req,prerequisites=['prior/model.json'],
                           artifact_inputs={'prior/model.json':{'task':ident,'path':'out/model.json'}})
        evidence=self.drive(owner,self.register(owner,can_read))
        self.assertEqual(evidence['status'],'ACCEPTED',evidence.get('note'))
        self.assertEqual(evidence['parent'],ident)

    def test_missing_prerequisite_persists_and_resumes_same_task(self):
        self.script('run.py',"from pathlib import Path\nPath('out/result.json').write_text('{\"passed\":1}')\n")
        owner,req=self.new()
        ident=self.register(owner,self.spec(req,prerequisites=['dataset.csv']))
        blocked=self.drive(owner,ident)
        self.assertEqual(blocked['status'],'BLOCKED')
        self.assertEqual(blocked['attempt'],0)
        self.assertIn('dataset.csv',blocked['note'])
        self.script('dataset.csv','x,y\n1,2\n')
        agent9.api(dict(action='continue',id=owner['id'],managed=True,execution117=True))
        ended=self.drive(owner,ident)
        self.assertEqual(ended['status'],'ACCEPTED',ended.get('note'))
        self.assertEqual(ended['attempt'],1)

    def test_failed_real_process_is_saved_without_acceptance(self):
        self.script('run.py','import sys\nprint("real error", file=sys.stderr)\nraise SystemExit(7)\n')
        owner,req=self.new()
        ended=self.drive(owner,self.register(owner,self.spec(req)))
        self.assertEqual(ended['status'],'FAILED')
        run,live=controller117.journal(ended)
        self.assertEqual(live['steps'][0]['exit'],7)
        self.assertIn('real error',(run/'step-1.stderr.log').read_text())
        with studio.db() as c:
            self.assertEqual(controller117.project(c,'generic')['completed'],0)

    def test_fourth_execution_enters_review_when_project_has_no_acceptance(self):
        self.script('run.py',"from pathlib import Path\nPath('out/result.json').write_text('{\"passed\":1}')")
        owner,req=self.new()
        with studio.db() as c:
            project116.set_rounds(c,'generic',3)
        self.drive(owner,self.register(owner,self.spec(req)))
        with studio.db() as c:
            state=agent9.get(c,owner['id'])
            self.assertEqual(project116.rounds(c,'generic'),4)
        self.assertEqual(state['phase'],'project-review')
        self.assertEqual(state['projectReview']['stage'],'diagnose')

    def test_optional_quota_hold_queues_without_starting_a_process(self):
        self.script('run.py',"raise RuntimeError('should remain queued')\n")
        owner,req=self.new()
        (self.dbroot/'execution117.json').write_text('{"allow_local_at_quota_pause":false}')
        ident=self.register(owner,self.spec(req))
        with patch('routing.choose',return_value=(None,routing.FiveHourPause({'o':None}))):
            agent9.tick(owner['id'])
        self.assertEqual(self.status(ident)['status'],'READY')
        self.assertEqual(self.status(ident)['attempt'],0)
        self.assertEqual(agent9.api(dict(action='get',id=owner['id']))['state'],'paused')

    def test_real_paused_program_resumes_from_hashed_checkpoint(self):
        self.script('run.py', '''import sys, time
from pathlib import Path
if len(sys.argv)>1:
    assert Path(sys.argv[1]).read_text()=='iteration 1'
    Path('out/result.json').write_text('{"passed":1}')
else:
    Path('out/checkpoint.json').write_text('iteration 1')
    time.sleep(12)
''')
        owner,req=self.new()
        spec=self.spec(req,checkpoint={'path':'out/checkpoint.json','resume_args':['{checkpoint}']})
        ident=self.register(owner,spec)
        agent9.tick(owner['id'])
        checkpoint=engine.task_dir(self.dbroot,ident)/'workspace'/'out'/'checkpoint.json'
        deadline=time.monotonic()+8
        while not checkpoint.exists() and time.monotonic()<deadline:
            time.sleep(.05)
        self.assertTrue(checkpoint.exists())
        agent9.api(dict(action='pause',id=owner['id']))
        held=self.drive(owner,ident)
        self.assertEqual(held['status'],'PAUSED',held.get('note'))
        run,live=controller117.journal(held)
        self.assertEqual(live['checkpoint_sha256'],engine.path_hash(checkpoint))
        self.assertGreater(live['interrupted']['pid'],0)
        agent9.api(dict(action='continue',id=owner['id'],managed=True,execution117=True))
        ended=self.drive(owner,ident)
        self.assertEqual(ended['status'],'ACCEPTED',ended.get('note'))
        self.assertEqual(ended['attempt'],2)

    def test_review_dispatches_validated_task_instead_of_returning_to_discussion(self):
        self.script('run.py',"from pathlib import Path\nPath('out/result.json').write_text('{\\\"passed\\\":1}')")
        owner,req=self.new()
        with studio.db() as c:
            project=controller117.project(c,owner['topic'])
        owner.update(phase='project-review',projectReview={'stage':'decide','consecutive':4})
        decision={'action':'continue','reason':'有新的資料條件可檢驗',
                  'target':project['items'][0]['title'],'plan':'重跑統一控制條件下的最小例子並寫出報告',
                  'verify':'確認 JSON 欄位保存測試成功次數','task':self.spec(req)}
        agent9.finish_project_review(owner,json.dumps(decision),'o',project,owner['projectReview'])
        self.assertEqual(owner['phase'],'execution117')
        self.assertEqual(self.status(owner['task117'])['status'],'READY')

    def test_paired_evaluator_rejects_mismatched_conditions_and_reused_seeds(self):
        self.script('run.py','''from pathlib import Path
import json, random, sys
seeds=[11,12,13,14]
baseline=[]; candidate=[]
for seed in seeds:
    random.seed(seed)
    draw=random.random()
    baseline.append(draw<.40)
    candidate.append(draw<.85)
conditions={'episodes':4,'family':'sample_comparison'}
Path('out/result.json').write_text(json.dumps({
    'baseline':{'seeds':seeds,'success':baseline,'evaluation':conditions},
    'candidate':{'seeds':seeds,'success':candidate,
                 'evaluation':{**conditions,'family':sys.argv[1]}},
}))
''')
        owner,req=self.new()
        rules={'pairing':{'artifact':'out/result.json'},
               'metric':{'artifact':'out/result.json','key':'delta','op':'>','value':0}}
        spec=self.spec(req,task_type='paired_comparison',commands=[['python','run.py','sample_comparison']],
                       acceptance_criteria=rules,conditions={'seeds':[11,12,13,14],'batch':'first'})
        good=self.drive(owner,self.register(owner,spec))
        self.assertEqual(good['status'],'ACCEPTED',good.get('note'))
        self.assertGreater(good['validation']['paired']['delta'],0)
        with studio.db() as c:
            owner=agent9.get(c,owner['id'])
        with self.assertRaisesRegex(ValueError,'種子與開發實驗重疊'):
            self.register(owner,{**spec,'task_type':'independent_acceptance'})
        invalid={**spec,'conditions':{**spec['conditions'],'batch':'second'},
                 'commands':[['python','run.py','mismatched']]}
        failed=self.drive(owner,self.register(owner,invalid))
        self.assertEqual(failed['status'],'FAILED')
        self.assertFalse(failed['validation']['checks']['pairing'])

    def test_backup_resume_and_rollback_preserve_existing_job(self):
        owner,_=self.new()
        with studio.db() as c:
            owner.update(state='paused', phase='think',history=[{'round':39}])
            c.execute("INSERT OR REPLACE INTO preferences VALUES ('codexPaused',1)")
            agent9.save(c,owner)
        backup=migrate117.backup(self.base/'backup.sqlite')
        self.assertGreater(backup.stat().st_size,0)
        note=self.script('handoff.md','持續同一研究')
        self.assertEqual(migrate117.resume(job=owner['id'],handoff=note),owner['id'])
        with studio.db() as c:
            current=agent9.get(c,owner['id'])
            self.assertEqual(current['history'],[{'round':39}])
            self.assertEqual(current['handoff117'],'持續同一研究')
            self.assertTrue(studio.paused(c))
        self.assertEqual(migrate117.rollback(),1)
        with studio.db() as c:
            old=agent9.get(c,owner['id'])
            self.assertEqual(old['history'],[{'round':39}])
            self.assertNotIn('execution117',old)
            self.assertTrue(studio.paused(c))

    @unittest.skipIf(shutil.which('sumo'),'此測試檢查沒有 SUMO binary 的實際前置阻塞')
    def test_sumo_profile_gates_real_environment(self):
        self.script('network.sumocfg','<configuration></configuration>')
        self.script('run.py','raise RuntimeError("environment gate must stop this")\n')
        owner,req=self.new('sumo')
        state=self.drive(owner,self.register(owner,self.spec(req,task_type='smoke_test')))
        self.assertEqual(state['status'],'BLOCKED',state.get('note'))
        self.assertIn('sumo binary',state['note'])
        self.assertEqual(controller117.journal(state)[1].get('steps'),[])

    def test_round39_fixture_switches_to_execution_and_surfaces_real_prerequisite_error(self):
        owner,req=self.new(takeover12.TOPIC)
        owner['takeover12']={'paired':{'seed_start':42000,'seed_end':42015}}
        owner['history']=[{'round':i} for i in range(1,40)]
        diagnostic={'exit':0,'files':{'research-progress.json':json.dumps({
            'test':'offscreen 重複診斷','finding':'影像非零','limits':'只完成診斷，沒有新候選模型'})}}
        owner['versions']=[{'result':diagnostic},{'result':diagnostic}]
        controller117.carry_diagnostics(owner)
        self.assertEqual(owner['diagnostic117'],2)
        facts={'intersection':True,'baseline':{'episodes':30,'crashes':9},
               'diagnosis':{'pairs':16,'baseline_success':7}}
        owner['handoff117']='第39輪：已驗證 offscreen 非零，原版 7/16，尚無新候選模型。'
        with studio.db() as c:
            for item in project116.requirements(c,owner['topic']):
                project116.change(c,owner['topic'],{'action':'acceptance-remove','requirement':item['id']})
            c.execute('INSERT OR REPLACE INTO project116 VALUES(?,?,?)',(owner['id'],owner['topic'],json.dumps(facts)))
            progress=controller117.project(c,owner['topic'])
        self.assertEqual((progress['completed'],progress['total']),(3,4))
        req=next(item['requirement_id'] for item in progress['items'] if item.get('independent'))
        with self.assertRaisesRegex(ValueError,'已達純診斷'):
            agent9.decide(owner,json.dumps({'action':'read','reason':'再確認環境','paths':['README.md']}),'o')
        spec=self.spec(req,task_type='training',prerequisites=['submission/models/best_model.keras','train_sampling.py'],
                       commands=[['python','train_sampling.py'],['python','load.py']],
                       conditions={'seeds':list(range(42000,42016)),'comparison':['baseline_sampling','dagger_sampling']},
                       expected_artifacts=['out/candidate.keras','out/load.json','out/train.json'],
                       acceptance_criteria={'training':{'artifact':'out/train.json','model':'out/candidate.keras'},
                                            'model_load':{'artifact':'out/load.json','model':'out/candidate.keras'}})
        task=self.drive(owner,self.register(owner,spec))
        self.assertEqual(task['status'],'BLOCKED')
        self.assertIn('submission/models/best_model.keras',task['note'])
        self.assertEqual(task['attempt'],0)
        self.assertNotIn('validation',task)
        with studio.db() as c:
            self.assertEqual(len(agent9.get(c,owner['id'])['versions']),2)


if __name__=='__main__':
    unittest.main()
