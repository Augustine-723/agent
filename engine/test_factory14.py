import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import Duo
import factory14
import execution11
import research117
import studio
import tools14
import workspace11
import agent9
import controller117

IMAGE='sha256:'+'a'*64


class FactoryTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,'ROOT',self.root/'state'))
        Duo.initialize_runtime()
        self.work=self.root/'blank'
        self.work.mkdir()
        workspace11.configure('test',{'path':str(self.work)})
        self.spec={'id':'factory.sum','description':'sum numbers',
                   'program':'import sys,json\nprint(json.dumps({"total":sum(json.load(open(sys.argv[1])))}))\n',
                   'cases':[{'input':[1,2],'expected':{'total':3}},{'input':[],'expected':{'total':0}}]}
        self.proposal=self.root/'factory.json'
        self.proposal.write_text(json.dumps(self.spec))
        self.sha=tools14.digest(self.spec)

    def fake_container(self,env,cfg,work,prefix,entry,args,logfile,publish,cancel,**kwargs):
        # Docker boundary fixture: never executes generated code on the host.
        self.assertEqual(env,{'backend':'factory','image':IMAGE,'gpu':False})
        self.assertEqual(cfg['gpu'],'cpu')
        self.assertLessEqual(cfg['timeout'],30)
        self.assertEqual(entry,'run.py')
        self.assertEqual(args,['input.json'])
        self.assertEqual({p.name for p in work.iterdir()},{'input.json','run.py'})
        result={'total':sum(json.loads((work/'input.json').read_text()))}
        logs={'combined':'step.log','stdout':'step.stdout.log','stderr':'step.stderr.log'}
        for key,name in logs.items():
            (logfile.parent/name).write_text(json.dumps(result) if key!='stderr' else '')
        return {'exit':0,'pid':123,'argv':['docker','run'],'started_at':1,'ended_at':2,
                'elapsed_s':1,'logs':logs,'backend':'factory','log':''}

    def approve_fixture(self):
        with patch('factory14.inspect_image',return_value=IMAGE),patch('execution11.run',side_effect=self.fake_container):
            report=factory14.review(studio.ROOT,self.proposal)
        self.assertTrue(report['passed'])
        return tools14.approve_factory(studio.ROOT,'test',self.proposal,self.sha)

    def test_discovery_no_process_or_install(self):
        with patch('shutil.which',side_effect=lambda name:'/fake' if name=='git' else None),patch('subprocess.run') as proc:
            self.assertEqual([r['name'] for r in factory14.discover() if r['state']=='DISCOVERED'],['git'])
            proc.assert_not_called()

    def test_candidate_validation_does_not_execute_code(self):
        (self.work/'factory.json').write_text(json.dumps(self.spec))
        argv=['tool','factory.validate','factory.json','out/factory.json']
        bound=tools14.resolve_commands(studio.ROOT,'test',[argv])
        with patch('execution11.run') as runtime:
            tools14.execute(self.work,argv,bound['factory.validate'])
            runtime.assert_not_called()
        result=json.loads((self.work/'out/factory.json').read_text())
        self.assertEqual(result['sha256'],self.sha)
        self.assertTrue(result['syntax_valid'])
        self.assertNotIn(self.spec['id'],tools14.approved(studio.ROOT,'test'))

    def test_failed_fixture_never_approves(self):
        self.spec['cases'][0]['expected']={'total':999}
        self.proposal.write_text(json.dumps(self.spec))
        with patch('factory14.inspect_image',return_value=IMAGE),patch('execution11.run',side_effect=self.fake_container):
            report=factory14.review(studio.ROOT,self.proposal)
        self.assertFalse(report['passed'])
        with self.assertRaisesRegex(ValueError,'未通過'):
            tools14.approve_factory(studio.ROOT,'test',self.proposal,tools14.digest(self.spec))

    def test_registry_exact_binding_scope_and_revoke(self):
        with self.assertRaisesRegex(ValueError,'缺少'):
            tools14.approve_factory(studio.ROOT,'test',self.proposal,self.sha)
        self.approve_fixture()
        argv=['tool','factory.sum','data.json','out/result.json']
        bound=tools14.resolve_commands(studio.ROOT,'test',[argv])
        self.assertEqual(bound['factory.sum']['image'],IMAGE)
        with self.assertRaises(ValueError):
            tools14.resolve_commands(studio.ROOT,'other',[argv])
        with self.assertRaisesRegex(ValueError,'Docker'):
            tools14.execute(self.work,argv,bound['factory.sum'])
        with patch('factory14.implementation_hash',return_value='changed'):
            with self.assertRaises(ValueError):
                tools14.resolve_commands(studio.ROOT,'test',[argv])
        tools14.revoke(studio.ROOT,'test','factory.sum',self.sha)
        self.assertNotIn('factory.sum',tools14.approved(studio.ROOT,'test'))

    def test_generated_tool_integrated_supervisor_receipt(self):
        self.approve_fixture()
        argv=['tool','factory.sum','data.json','out/result.json']
        run=self.root/'task'/'attempt-1'
        work=run.parent/'workspace'
        run.mkdir(parents=True)
        work.mkdir()
        (work/'data.json').write_text('[4,5]')
        spec={'commands':[argv],'tool_bindings':tools14.resolve_commands(studio.ROOT,'test',[argv]),
              'expected_artifacts':['out/result.json'],'acceptance_criteria':{}}
        request={'spec':spec,'cfg':{'timeout':30},'originals':{},'inputs':{},
                 'tool_root':str(studio.ROOT),'tool_topic':'test'}
        research117.atomic(run/'request.json',request)
        with patch('execution11.run',side_effect=self.fake_container):
            research117.supervise(run)
        live=research117.read_json(run/'live.json')
        self.assertEqual(live['status'],'ACCEPTED',live)
        self.assertTrue(live['validation']['checks']['tool_receipts'])
        self.assertEqual(json.loads((work/'out/result.json').read_text()),{'total':9})
        (run/'step-1.factory.json').unlink()
        proof=research117.validate_evidence(work,run,spec,live['steps'],{},{},None)
        self.assertFalse(proof['valid'])

    def test_small_docker_profile(self):
        cmd=execution11.docker_base('test',False,small=True)
        for option in ['--network=none','--memory=256m','--pids-limit=32','--pull=never']:
            self.assertIn(option,cmd)
        self.assertEqual(cmd[cmd.index('--cpus')+1],'1')
        self.assertIn('--read-only',cmd)

    def test_factory_run_uses_readonly_mount_no_host_python(self):
        with patch('execution11.local_docker'),patch('execution11.subprocess.Popen',side_effect=OSError('fixture stop')) as popen:
            with self.assertRaises(OSError):
                execution11.run({'backend':'factory','image':IMAGE,'gpu':False},
                    {'gpu':'cpu','timeout':3},self.work,'','run.py',['input.json'],self.root/'test.log',
                    lambda *_:None,lambda:False)
        args=popen.call_args.args[0]
        self.assertEqual(args[:2],['docker','run'])
        self.assertTrue(args[args.index('--mount')+1].endswith('target=/work,readonly'))
        self.assertEqual(args[-6:],[IMAGE,'python','-u','-B','run.py','input.json'])
        self.assertNotIn('--privileged',args)

    def test_re_review_failure_invalidates_previous_receipt(self):
        self.approve_fixture()
        tools14.revoke(studio.ROOT,'test','factory.sum',self.sha)
        with patch('factory14.inspect_image',side_effect=execution11.Blocked('docker missing')):
            with self.assertRaises(execution11.Blocked):
                factory14.review(studio.ROOT,self.proposal)
        with self.assertRaisesRegex(ValueError,'缺少'):
            tools14.approve_factory(studio.ROOT,'test',self.proposal,self.sha)
