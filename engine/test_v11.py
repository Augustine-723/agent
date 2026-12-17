import io
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import agent9
import execution11
import research11
import studio
import workspace11 as ws


class Workspaces(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=pathlib.Path(temp.name)
        mock=patch.object(studio,'ROOT',self.root/'db')
        mock.start()
        self.addCleanup(mock.stop)
        studio.init()
        agent9.init()
        self.topic='topic-α'
        self.request=dict(action='new',topic=self.topic,mode='agent',managed=True,goal='Intersection',gm='gemini-example')

    def upload_zip(self,files,topic=None,name='Intersection 原檔.zip'):
        fp=io.BytesIO()
        with zipfile.ZipFile(fp,'w') as z:
            for path,text in files.items():z.writestr(path,text)
        data=fp.getvalue()
        return ws.receive(topic or self.topic,name,io.BytesIO(data),len(data))

    def test_zip_rejects_traversal_duplicate_and_symlink(self):
        for records in ({'../x.py':'a'},{'a.py':'x','A.py':'y'}):
            with self.assertRaises(ValueError):self.upload_zip(records)
        fp=io.BytesIO()
        with zipfile.ZipFile(fp,'w') as z:
            link=zipfile.ZipInfo('link.py')
            link.create_system=3
            link.external_attr=0o120777<<16
            z.writestr(link,'/etc/passwd')
        data=fp.getvalue()
        with self.assertRaises(ValueError):
            ws.receive(self.topic,'link.zip',io.BytesIO(data),len(data))
        self.assertEqual(ws.overview(self.topic)['count'],0)

    def test_zip_persists_original_and_scope(self):
        payload={'final_CC/requirements.txt':'tensorflow==2.21.0\nhighway-env==1.12.1\n',
                 'final_CC/test_model.py':'import highway_env',
                 'final_CC/submission/models/best_model.keras':b'model'}
        info=self.upload_zip(payload)
        self.assertEqual(info['name'],'Intersection 原檔.zip')
        self.assertTrue((ws.topic_root(self.topic)/'uploads'/info['stored']/info['name']).is_file())
        between=ws.overview(self.topic)
        self.assertEqual(between['models'],['final_CC/submission/models/best_model.keras'])
        self.assertEqual(ws.overview('other')['count'],0)
        duplicate=self.upload_zip(payload)
        self.assertNotEqual(duplicate['stored'],info['stored'])
        self.assertEqual(ws.overview(self.topic)['count'],6)

    def test_attach_empty_task_then_require_weights(self):
        task=agent9.api(self.request)
        self.assertTrue(agent9.tick())
        req={'action':'get','id':task['id']}
        empty=agent9.api(req)
        self.assertEqual(empty['state'],'blocked')
        self.assertEqual(empty['calls'],0)
        self.upload_zip({'final_CC/test_model.py':'import highway_env',
                         'final_CC/requirements.txt':'tensorflow\nhighway-env\n'})
        agent9.api(dict(action='continue',id=task['id'],managed=True))
        self.assertTrue(agent9.tick())
        blocked=agent9.api(req)
        self.assertEqual(blocked['state'],'blocked')
        self.assertIn('best_model.keras',blocked['note'])
        self.assertEqual(blocked['calls'],0)

    def test_local_mapping_persists_and_does_not_walk_symlink(self):
        project=self.root/'project'
        project.mkdir()
        (project/'run.py').write_text('print("native")')
        (project/'report.csv').write_text('seed,value\n3,4\n')
        (project/'workspace.txt').symlink_to(self.root/'elsewhere')
        ws.configure(self.topic,dict(path=str(project),backend='native',trusted=True))
        agent9.init()
        view=ws.overview(self.topic)
        self.assertEqual(view['settings']['path'],str(project))
        self.assertEqual(view['count'],2)
        self.assertEqual(view['data'],1)
        with self.assertRaises(ValueError):ws.configure(self.topic,{'path':'relative/directory'})
        ws.configure(self.topic,{'path':str(self.root/'future')})
        self.assertIn('找不到',ws.overview(self.topic)['warning'])

    def test_workspace_text_can_be_requested_without_reupload(self):
        self.upload_zip({'diagnostics/run.csv':'seed,success\n3,1\n'})
        record=agent9.api(self.request)
        with studio.db() as c:stored=agent9.get(c,record['id'])
        research11.provide_files(stored,['diagnostics/run.csv'])
        self.assertIn('3,1',research11.prompt_context(stored))
        with self.assertRaises(ValueError):research11.provide_files(stored,['../run.csv'])

    def test_native_pipeline_logs_and_keeps_original(self):
        project=self.root/'project'
        project.mkdir()
        p=project/'run.py'
        original="from pathlib import Path\nprint('started',flush=True)\nimport time\ntime.sleep(1.4)\nPath('out/result.csv').write_text('ok,value\\n1,42\\n')\nprint('done',flush=True)\n"
        p.write_text(original)
        ws.configure(self.topic,dict(path=str(project),backend='native',python=sys.executable,trusted=True,
                                      gpu='cpu',action='run',timeout=15))
        record=agent9.api(self.request)
        self.assertTrue(agent9.tick() and agent9.tick())
        r=agent9.api({'action':'get','id':record['id']})
        self.assertEqual(r['state'],'done')
        self.assertIn('started',r['live']['text'])
        self.assertIn('done',r['live']['text'])
        self.assertEqual(p.read_text(),original)
        self.assertTrue(pathlib.Path(r['runPath']).is_relative_to(project/'.duo-runs'))
        body=agent9.api(dict(action='artifact',id=r['id'],run=1,name='result.csv'))
        self.assertIn('1,42',body)


class EnvironmentTests(unittest.TestCase):
    def test_gpu_require_uses_framework_probe(self):
        spec={'family':'intersection'}
        cfg={'gpu':'require'}
        with self.assertRaises(execution11.Blocked):
            execution11.check_probe({'missing':[],'gpu':{'tensorflow':[]}},cfg,spec)
        execution11.check_probe({'missing':[],'gpu':{'tensorflow':['GPU:0']}},cfg,spec)
        self.assertIn('--gpus',execution11.docker_base('research',True))
        self.assertIn('--network=none',execution11.docker_base('research',True))

    def test_detect_without_installed_packages(self):
        with tempfile.TemporaryDirectory() as root:
            p=pathlib.Path(root,'requirements.txt')
            p.write_text('tensorflow==2.21.0\nhighway-env==1.12.1\n')
            t=pathlib.Path(root,'test_model.py')
            t.write_text('import gymnasium')
            out=execution11.identify({'final_CC/requirements.txt':p,'final_CC/test_model.py':t},{})
            self.assertEqual(out['family'],'intersection')
            self.assertEqual(out['prefix'],'final_CC')
            self.assertTrue({'highway_env','tensorflow','gymnasium'}<=set(out['modules']))
