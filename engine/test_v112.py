import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import Duo
import agent9
import execution11
import studio
import takeover12
import workspace11


class GeneralWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        root=patch.object(studio,'ROOT',self.root/'registry')
        root.start()
        self.addCleanup(root.stop)
        studio.init()
        agent9.init()
        takeover12.init()

    def test_default_boot_does_not_enroll_or_resume_any_task(self):
        with patch('takeover12.enroll') as enroll:
            self.assertIsNone(Duo.initialize_runtime())
            enroll.assert_not_called()
        study=takeover12.enroll(self.root/'existing',sys.executable)
        with studio.db() as conn:
            job=agent9.get(conn,study['job'])
            job['state']='waiting'
            agent9.save(conn,job)
        Duo.initialize_runtime()
        view=agent9.api({'action':'get','id':study['job']})
        self.assertEqual(view['state'],'paused')
        self.assertEqual(view['phase'],'intersection-verify')
        self.assertFalse(agent9.tick())
        self.assertFalse(Duo.open_preset)

    def test_explicit_preset_can_enroll(self):
        with patch('takeover12.enroll',return_value={'job':'example'}) as enroll:
            self.assertEqual(Duo.initialize_runtime(True)['job'],'example')
            enroll.assert_called_once_with(retry=True)
            self.assertTrue(Duo.open_preset)

    def new(self,topic,goal):
        return agent9.api(dict(action='new',topic=topic,mode='agent',managed=True,workflow='general',
                               goal=goal,gm='gemini-example'))

    def test_general_analysis_does_not_run_course_code_or_probe_executor(self):
        root=self.root/'data'
        root.mkdir()
        (root/'test_model.py').write_text('import highway_env\nraise RuntimeError("do not run")')
        (root/'results.csv').write_text('product,orders\nA,4\n')
        workspace11.configure('data',{'path':str(root),'action':'analysis'})
        r=self.new('data','解讀訂單 CSV')
        with patch('execution11.choose') as choose:
            self.assertTrue(agent9.tick())
            choose.assert_not_called()
        r=agent9.api(dict(action='get',id=r['id']))
        self.assertEqual(r['phase'],'think')
        self.assertTrue(r['general'])
        self.assertFalse(r['outcome']['runs'])
        with studio.db() as conn:job=agent9.get(conn,r['id'])
        with self.assertRaisesRegex(execution11.Blocked,'唯讀'):
            agent9.decide(job,json.dumps(dict(action='run',reason='test',changes={'run.py':'x=42'})),'o')

    def test_two_independent_workspaces_execute_their_own_python_entry(self):
        for topic,entry,text in [('sales','inspect_sales.py','sales 42'),('notes','summarize_notes.py','notes 17')]:
            root=self.root/topic
            root.mkdir()
            (root/entry).write_text(f"from pathlib import Path\nPath('out/result.txt').write_text({text!r})\n")
            workspace11.configure(topic,dict(path=str(root),backend='native',trusted=True,
                                             python=sys.executable,gpu='cpu',action='run',entry=entry))
            r=self.new(topic,'執行各自的報告')
            self.assertTrue(agent9.tick() and agent9.tick())
            status=agent9.api(dict(action='get',id=r['id']))
            self.assertEqual(status['state'],'done')
            self.assertEqual(agent9.api(dict(action='artifact',id=r['id'],run=1,name='result.txt')),text)
            self.assertFalse((root/'out').exists())

    def test_explicit_generic_custom_entry_decision(self):
        r=self.new('docs','產生摘要')
        with studio.db() as conn:job=agent9.get(conn,r['id'])
        agent9.decide(job,json.dumps(dict(action='run',reason='prepare',entry='tools/report.py',
                                          changes={'tools/report.py':'print(1)'})),'o')
        self.assertEqual(job['generatedEntry112'],'tools/report.py')
        self.assertEqual(job['phase'],'workspace-generated')


class TensorFlowLoaderTests(unittest.TestCase):
    def test_library_retry_is_scoped_to_child_and_only_kept_if_gpu_appears(self):
        cpu={'modules':{'tensorflow':'2.21.0'},'gpu':{'tensorflow':[]},'missing':[]}
        gpu={'modules':{'tensorflow':'2.21.0'},'gpu':{'tensorflow':['GPU:0']},'missing':[]}
        cfg={'gpu':'auto'}
        spec={'requirements':[],'modules':['tensorflow'],'family':'tensorflow'}
        with patch('execution11.probe_command',side_effect=[cpu,gpu]) as probe, \
             patch('execution11.cuda_package_paths',return_value={'LD_LIBRARY_PATH':'/venv/nvidia/lib'}):
            result,paths=execution11.native_probe('python',cfg,spec,Path('.'),['RTX'])
        self.assertTrue(result['cuda_library_retry'])
        self.assertEqual(result['gpu']['tensorflow'],['GPU:0'])
        self.assertEqual(probe.call_args.kwargs['overrides'],paths)
        with patch('execution11.probe_command',side_effect=[cpu,cpu]), \
             patch('execution11.cuda_package_paths',return_value={'LD_LIBRARY_PATH':'/venv/nvidia/lib'}):
            result,paths=execution11.native_probe('python',cfg,spec,Path('.'),['RTX'])
        self.assertTrue(result['cuda_library_retry'])
        self.assertEqual(paths,{})
