import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agent9
import dual_host15 as controller
import dual_worker15 as worker
import scheduler15
import studio


class DualHostTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.old=studio.ROOT
        studio.ROOT=self.root/'state'
        self.addCleanup(setattr,studio,'ROOT',self.old)
        studio.init()
        agent9.init()
        self.work=self.root/'workspace'
        self.work.mkdir()
        self.host={'transport':'local','python':sys.executable,'worker':str(Path(worker.__file__).resolve()),
                   'workdir':str(self.work),'gpu':{'enabled':False,'device_id':'0','max_concurrent_jobs':1},
                   'role_tags':['learner','eval']}
        self.remote={**self.host,'transport':'ssh','ssh_alias':'gpu-worker','gpu':{**self.host['gpu'],'enabled':True}}
        self.profile={'topic':'topic','role':'learner','gpu':True,'argv_by_host':{'host_a':[sys.executable,'train.py'],'host_b':[sys.executable,'train.py']},
                      'timeout_s':10,'artifacts':['metrics.json'],'summary':'metrics.json'}
        self.cfg={'schema_version':1,'hosts':{'host_a':self.host,'host_b':self.remote},'profiles':{'train':self.profile}}
        self.write_config()

    def write_config(self):
        (studio.ROOT/'dual_hosts.json').write_text(json.dumps(self.cfg))

    def spec(self,run='r1',device=None,code='import os,pathlib; pathlib.Path(os.environ["DUO_RUN_DIR"],"metrics.json").write_text("{}")'):
        return dict(run_id=run,host='host_a',fingerprint=run,workdir=str(self.work),
                    argv=[sys.executable,'-c',code],device=device,timeout_s=10,
                    artifacts=['metrics.json'],summary='metrics.json',frozen={},test_fast=True)

    def test_dispatch_cpu_controller_gpu_worker_and_duplicate(self):
        with patch.object(controller,'call',side_effect=lambda h,a,s:{**s,'state':'RUNNING','updated_at':__import__('time').time()}) as remote:
            first=controller.dispatch('run1','train')
            second=controller.dispatch('run1','train')
            self.assertEqual(first['host'],'host_b')
            self.assertEqual(first,second)
            self.assertEqual(remote.call_count,1)
            with self.assertRaises(ValueError):
                controller.dispatch('run2','train')

    def test_worker_real_process_and_required_artifacts(self):
        spec=self.spec()
        worker.launch(spec,detached=False)
        result=worker.execute(spec)
        self.assertEqual(result['state'],'COMPLETE')
        self.assertEqual(worker.launch(spec,detached=False),result)
        self.assertEqual(worker.execute(spec),result)
        for run,code in [('r2','raise SystemExit(3)'),('r3','pass')]:
            s=self.spec(run,code=code)
            worker.launch(s,detached=False)
            self.assertEqual(worker.execute(s)['state'],'FAILED')

    def test_gpu_lock_conflict(self):
        with patch.object(Path,'home',return_value=self.root):
            held=worker.lock_handle(self.root/'.duo-gpu-locks'/'0.lock')
            self.addCleanup(held.close)
            s=self.spec(device='0')
            worker.launch(s,detached=False)
            self.assertEqual(worker.execute(s)['reason'],'GPU_BUSY')
            self.assertFalse((self.work/'runs/r1/train.log').exists())

    def test_kernel_lock_cross_process(self):
        lock=self.root/'physical.lock'
        held=worker.lock_handle(lock)
        self.addCleanup(held.close)
        code='import sys; from pathlib import Path; from dual_worker15 import lock_handle; sys.exit(0 if lock_handle(Path(sys.argv[1])) is None else 1)'
        result=subprocess.run([sys.executable,'-c',code,str(lock)],cwd=Path(worker.__file__).parent)
        self.assertEqual(result.returncode,0)
        held.close()
        result=subprocess.run([sys.executable,'-c',code,str(lock)],cwd=Path(worker.__file__).parent)
        self.assertEqual(result.returncode,1)

    def test_bad_summary_never_completes(self):
        def invalid(h,a,spec):
            return {**{k:spec[k] for k in ('run_id','host','fingerprint')},'state':'COMPLETE','exit_code':0,
                    'artifacts':{'metrics.json':{'sha256':'0'*64}},'summary':base64.b64encode(b'{}').decode()}
        with patch.object(controller,'call',side_effect=invalid):
            controller.dispatch('run1','train')
        self.assertEqual(controller.rows()[0]['state'],'UNKNOWN')
        with studio.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM dual_events15').fetchone()[0],0)

    def test_frozen_file_integrity(self):
        s=self.spec()
        (self.work/'frozen').write_text('changed')
        s['frozen']={'frozen':'0'*64}
        worker.launch(s,detached=False)
        self.assertEqual(worker.execute(s)['state'],'FAILED')

    def test_disconnect_recovery_terminal_event_is_unique(self):
        with patch.object(controller,'call',side_effect=subprocess.TimeoutExpired('ssh',1)):
            controller.dispatch('run1','train')
            controller.watch('topic')
            controller.watch('topic')
        self.assertEqual(controller.rows()[0]['state'],'HOST_OFFLINE')
        def terminal(host,action,spec):
            raw=b'{"success":1}'
            return {**{k:spec[k] for k in ('run_id','host','fingerprint')},'state':'COMPLETE','exit_code':0,
                    'artifacts':{'metrics.json':{'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}},
                    'summary':base64.b64encode(raw).decode()}
        with patch.object(controller,'call',side_effect=terminal) as remote:
            controller.watch('topic')
            controller.watch('topic')
            self.assertEqual(remote.call_count,1)
        self.assertEqual(controller.rows()[0]['state'],'COMPLETE')
        with studio.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM dual_events15').fetchone()[0],1)

    def test_scheduler_delegation_and_wake_ack(self):
        self.profile['wake_parent']='parent'
        self.write_config()
        raw=b'{}'
        def terminal(h,a,spec):
            return {**{k:spec[k] for k in ('run_id','host','fingerprint')},'state':'COMPLETE','exit_code':0,
                    'artifacts':{'metrics.json':{'sha256':hashlib.sha256(raw).hexdigest()}},'summary':base64.b64encode(raw).decode()}
        with patch.object(controller,'call',side_effect=terminal):
            controller.dispatch('run1','train')
        scheduler15.upsert('dual','dual_host_watch','topic',interval_s=60)
        with patch.object(agent9,'api',side_effect=[ValueError('busy'),{'id':'analysis-job'}]) as api:
            scheduler15.run_one('dual',slot='one')
            scheduler15.run_one('dual',slot='two')
            scheduler15.run_one('dual',slot='three')
            self.assertEqual(api.call_count,2)
            self.assertEqual(api.call_args_list[0].args[0]['integration_key'],api.call_args_list[1].args[0]['integration_key'])
        with studio.db() as c:
            self.assertEqual(c.execute('SELECT wake_job FROM dual_events15').fetchone()[0],'analysis-job')


if __name__=='__main__':
    unittest.main()
