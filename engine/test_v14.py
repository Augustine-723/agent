import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import Duo
import agent9
import herdr14
import native14
import research117
import studio
import personal130


class V14Test(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,'ROOT',self.root/'state'))
        Duo.initialize_runtime()

    def test_herdr_once_real_process_with_fake_client(self):
        # The transport contract is simulated; the spawned process is real.
        folder=self.root/'job'
        folder.mkdir()
        hc=self.root/'hc'
        hc.write_text('#!'+sys.executable+'\nimport subprocess,sys\n'
                      'args=sys.argv[1:]; assert args[:3]==["run","--bg","--no-parent"]\n'
                      'cwd=args[args.index("--cwd")+1]\n'
                      'subprocess.run(args[args.index("--")+1:],cwd=cwd,check=True)\n')
        hc.chmod(0o700)
        argv=[sys.executable,'-c','from pathlib import Path; p=Path("proof"); p.write_text(p.read_text()+"x" if p.exists() else "x")']
        with patch.object(herdr14,'executable',return_value=str(hc)):
            herdr14.start_once(folder,'duo-fixture',argv)
            herdr14.start_once(folder,'duo-fixture',argv)
        self.assertEqual((folder/'proof').read_text(),'x')
        self.assertEqual(research117.read_json(folder/'launch.json')['exit'],0)

    def test_pending_model_preserved_across_restart(self):
        view=agent9.api(dict(action='new',topic='test',goal='準備草稿',managed=True,adaptive=True,
                             workflow='duo-agent',prefer='o'))
        uid=view['id']
        def launch(root,pending):
            folder=herdr14.model_folder(root,pending)
            (folder/'launch.claim').mkdir(exist_ok=True)
        with patch.dict(os.environ,{'DUO_RUNTIME':'herdr'}),patch.object(herdr14,'executable',return_value='hc'),patch.object(herdr14,'launch_model',side_effect=launch):
            agent9.tick(uid)
            with studio.db() as c:
                record=agent9.get(c,uid)
                pending=record['assistant118']['pending_model14']
                record.update(state='busy')
                agent9.save(c,record)
            Duo.initialize_runtime()
            with studio.db() as c:
                record=agent9.get(c,uid)
                self.assertEqual(record['assistant118']['pending_model14']['id'],pending['id'])
                self.assertEqual(record['calls'],1)
                record.update(due=0)
                agent9.save(c,record)
            folder=herdr14.model_folder(studio.ROOT,pending)
            result={'action':'plan','reason':'草稿','instructions':'起草','verify':'查核','target_files':[],
                    'verify_commands':[],'deliverable':'draft'}
            with patch('accounts.invoke',return_value=json.dumps(result)) as model:
                herdr14.model_worker(folder)
                herdr14.model_worker(folder)
                self.assertEqual(model.call_count,1)
            agent9.tick(uid)
            with studio.db() as c:
                record=agent9.get(c,uid)
                self.assertEqual(record['assistant118']['stage'],'implement')
                self.assertEqual(record['calls'],1)

    def test_native_edit_rejects_unplanned_changes(self):
        work=self.root/'copy'
        work.mkdir()
        source=work/'a.py'
        source.write_text('x=1')
        settings={'targets':['a.py'],'baseline':{'a.py':research117.path_hash(source)}}
        source.write_text('x=2')
        self.assertEqual(native14.collect(work,settings),{'a.py':'x=2'})
        (work/'other.py').write_text('x=3')
        with self.assertRaises(ValueError):
            native14.collect(work,settings)

    def test_discovery_and_luna_do_not_duplicate(self):
        job=agent9.api(dict(action='new',topic='a',goal='研究',managed=True,adaptive=True,workflow='duo-agent'))
        first=agent9.api({'action':'odoo-discover','cursor':0})
        self.assertEqual([r['id'] for r in first['items']],[job['id']])
        self.assertFalse(agent9.api({'action':'odoo-discover','cursor':first['cursor']})['items'])
        self.assertEqual(agent9.api({'action':'set-priority','id':job['id'],'priority':1})['priority'],1)
        with studio.db() as c:
            record=agent9.get(c,job['id'])
            record.update(state='blocked',note='PRIVATE')
            agent9.save(c,record)
            agent9.save(c,record)
        events=personal130.api({'action':'luna-list'})
        self.assertEqual(len(events),1)
        self.assertNotIn('PRIVATE',json.dumps(events))
        self.assertTrue(personal130.api({'action':'luna-ack','id':events[0]['id']})['acknowledged'])
        self.assertEqual(personal130.api({'action':'luna-list'}),[])
