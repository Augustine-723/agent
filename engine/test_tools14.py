import hashlib
import json
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import patch

import Duo
import agent9
import controller117
import research117
import studio
import tools14
import workspace11


class ToolPipeline(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,'ROOT',self.root/'state'))
        Duo.initialize_runtime()
        self.work=self.root/'blank'
        self.work.mkdir()
        workspace11.configure('test',{'path':str(self.work)})

    def fixture(self):
        return {'id':'fetch.public-test','url':'https://example.org/data.json','description':'test',
                'fixture':[{'x':1}], 'expected_count':1}

    def approve(self):
        recipe=self.fixture()
        path=self.root/'recipe.json'
        path.write_text(json.dumps(recipe))
        tools14.approve(studio.ROOT,'test',path,tools14.digest(recipe))
        return recipe

    def test_real_tool_supervisor_from_blank(self):
        owner=agent9.api({'action':'new','topic':'test','goal':'驗證工具','managed':True,'adaptive':True,
                         'workflow':'duo-agent','prefer':'o'})
        key=owner['id']
        commands=[['tool','json.summary','data.json','out/summary.json'],
                  ['tool','file.sha256','data.json','out/hash.json']]
        plan={'action':'plan','reason':'使用內建工具','instructions':'讀取 JSON','verify':'數量及雜湊',
              'target_files':['data.json'],'verify_commands':commands}
        with patch('accounts.invoke',return_value=json.dumps(plan)):
            agent9.tick(key)
        with studio.db() as c:
            requirement=controller117.project(c,'test')['items'][0]['requirement_id']
        spec={'task_type':'data_preparation','hypothesis':'計算數量','requirement_id':requirement,
              'workspace':'topic','execution_backend':'auto','commands':commands,'prerequisites':[],
              'expected_artifacts':['out/summary.json','out/hash.json'],
              'acceptance_criteria':{'schema':{'artifact':'out/summary.json','required':{'count':'integer'}},
                                     'metric':{'artifact':'out/summary.json','key':'count','op':'==','value':2}},
              'resource_budget':{'timeout_s':10,'device':'cpu'}}
        body='[1,2]'
        with patch('accounts.invoke',return_value=json.dumps({'action':'task','reason':'執行','task':spec,'changes':{'data.json':body}})):
            agent9.tick(key)
        for _ in range(80):
            agent9.tick(key)
            state=agent9.api({'action':'get','id':key})
            if state['state'] in ('done','blocked','error'):
                break
            time.sleep(.15)
        self.assertEqual(state['state'],'done',state.get('note'))
        validation=state['experiment']['validation']
        self.assertTrue(validation['checks']['tool_receipts'])
        self.assertEqual(validation['metric']['actual'],2)
        self.assertEqual(state['calls'],2)
        self.assertFalse((self.work/'data.json').exists())
        with studio.db() as c:
            task=research117.get(c,state['experiment']['id'])
        path=research117.task_dir(studio.ROOT,task['id'])/'workspace'/'out'/'hash.json'
        self.assertEqual(json.loads(path.read_text())['sha256'],hashlib.sha256(body.encode()).hexdigest())

    def test_tool_receipt_detects_overwrite(self):
        work=self.work
        (work/'data.json').write_text('[1]')
        argv=['tool','json.summary','data.json','out/summary.json']
        config=tools14.resolve_commands(studio.ROOT,'test',[argv])
        receipt=tools14.execute(work,argv,config[argv[1]])
        (work/'out/summary.json').write_text('{"count":900}')
        run=self.root/'run'
        run.mkdir()
        (run/'stdout').write_text('DUO_TOOL_RESULT='+json.dumps(receipt))
        (run/'stderr').touch()
        proof=research117.validate_evidence(work,run,
            {'commands':[argv],'tool_bindings':config,'expected_artifacts':[argv[-1]],
             'acceptance_criteria':{}},
            [{'pid':1,'exit':0,'argv':argv,'started_at':1,'ended_at':2,'logs':{'stdout':'stdout','stderr':'stderr'}}],
            {},{},None)
        self.assertFalse(proof['valid'])
        self.assertFalse(proof['checks']['tool_receipts'])

    def test_registry_is_topic_scoped_and_requires_approval(self):
        recipe=self.fixture()
        with self.assertRaisesRegex(ValueError,'尚未'):
            tools14.resolve_commands(studio.ROOT,'test',[['tool',recipe['id'],'out/data.json']])
        self.approve()
        self.assertIn(recipe['id'],tools14.approved(studio.ROOT,'test'))
        self.assertNotIn(recipe['id'],tools14.approved(studio.ROOT,'other'))
        with self.assertRaises(ValueError):
            self.approve()
        with self.assertRaises(ValueError):
            tools14.revoke(studio.ROOT,'other',recipe['id'],tools14.digest(recipe))
        tools14.revoke(studio.ROOT,'test',recipe['id'],tools14.digest(recipe))
        self.assertNotIn(recipe['id'],tools14.approved(studio.ROOT,'test'))
        with self.assertRaises(ValueError):
            tools14.resolve_commands(studio.ROOT,'test',[['tool',recipe['id'],'out/data.json']])

    def test_collect_same_slot_dedup_and_no_model(self):
        recipe=self.approve()
        payload={'action':'collect14','topic':'test','tool':recipe['id'],'slot':'20261217T19'}
        first=agent9.api(payload)
        self.assertEqual(first['id'],agent9.api(payload)['id'])
        self.assertEqual(first['calls'],0)
        with self.assertRaisesRegex(ValueError,'已有工作'):
            agent9.api({**payload,'slot':'20261217T20'})
        self.assertEqual(first['experiment']['spec']['commands'][0][1],recipe['id'])

    def test_collection_change_detection_and_luna_outbox(self):
        import collection14,personal130
        recipe=self.approve()
        previous=None
        for slot,records in [('one',[{'a':1}]),('two',[{'a':1}]),('three',[{'a':2}])]:
            job=agent9.api({'action':'collect14','topic':'test','tool':recipe['id'],'slot':slot})
            with studio.db() as c:
                owner=agent9.get(c,job['id'])
                task=research117.get(c,owner['task117'])
            folder=research117.task_dir(studio.ROOT,task['id'])/'workspace'/'out'
            folder.mkdir(parents=True)
            output=folder/'data.json'
            output.write_text(json.dumps({'count':len(records),'records':records}))
            # Fixture evidence: the actual HTTP service is intentionally not contacted.
            task['validation']={'artifacts':{'out/data.json':{'sha256':research117.path_hash(output)}}}
            collection14.summarize(owner,task)
            self.assertEqual(owner['collection_result']['changed'],slot!='two')
            self.assertEqual(owner['collection_result']['previous_task'],previous)
            previous=task['id']
            owner.update(state='done')
            with studio.db() as c:
                agent9.save(c,owner)
        events=personal130.api({'action':'luna-list'})
        self.assertEqual(len(events),2)

    def test_https_rejects_private_and_bad_recipe(self):
        for url in ('http://example.org/a','https://user@example.org/a','https://example.org/a?token=secret','https://example.org:444/a'):
            with self.assertRaises(ValueError):
                tools14.recipe({**self.fixture(),'url':url})
        with patch.object(socket,'getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]):
            with self.assertRaisesRegex(ValueError,'非公開'):
                tools14.https_json('https://example.org/a')

    def test_input_symlink_and_output_replacement_rejected(self):
        (self.root/'outside.json').write_text('[]')
        (self.work/'link.json').symlink_to(self.root/'outside.json')
        argv=['tool','json.summary','link.json','out/value.json']
        bound=tools14.resolve_commands(studio.ROOT,'test',[argv])
        with self.assertRaises(ValueError):
            tools14.execute(self.work,argv,bound[argv[1]])
        (self.work/'data.json').write_text('[]')
        argv[2]='data.json'
        tools14.execute(self.work,argv,bound[argv[1]])
        with self.assertRaises(FileExistsError):
            tools14.execute(self.work,argv,bound[argv[1]])
