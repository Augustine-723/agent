import base64, io, json, tempfile, pathlib, unittest, zipfile
from unittest.mock import patch
import agent9 as a, studio, runner9
from accounts import Exhausted

def output(n=1,rc=0):
    return dict(exit=rc,files={'score.csv':'score\n'+str(n)},log='test '+str(n))

def change(n):
    return json.dumps(dict(action='run',reason='evaluate',changes={'run.py':f'print({n})'}))

class AgentTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.use(patch.object(studio,'ROOT',pathlib.Path(folder.name)))
        studio.init()
        a.init()
        self.choose=self.use(patch('routing.choose',return_value=('g','')))
        self.model=self.use(patch('accounts.invoke'))
        self.run=self.use(patch('runner9.run',return_value=output()))
    def use(self,mock):
        self.addCleanup(mock.stop)
        return mock.start()
    def create(self,**kwargs):
        d=dict(mode='agent',gm='gemini-test',goal='test',profile='standard',files={'x.csv':'v\n1\n2\n'})
        d.update(kwargs)
        self.id=a.api(dict(action='new',**d))['id']
    def api(self,act='get'):
        return a.api(dict(id=self.id,action=act))
    def steps(self,count):
        for _ in range(count):self.assertTrue(a.tick())
        return self.api()
    def test_stats(self):
        self.create(mode='stats')
        r=self.steps(1)
        self.assertIn('平均 1.5',r['report'])
        self.assertFalse(self.model.called or self.run.called or self.choose.called)
    def test_local(self):
        self.create(mode='local',files={'run.py':'pass'})
        self.assertEqual(self.steps(1)['calls'],0)
        self.run.assert_called_once()
    def test_cycle(self):
        self.create()
        self.model.side_effect=[change(1),json.dumps(dict(action='finish',reason='report'))]
        r=self.steps(3)
        self.assertEqual(r['report'],'report')
        self.assertIn('score.csv',self.model.call_args.args[-1])
        self.assertTrue(any(k.endswith('score.csv') for k in self.api('branch')['files']))
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(self.api('export')))) as z:
            self.assertEqual(z.read('v1/out/score.csv'),b'score\n1')
            self.assertEqual(z.read('original/x.csv'),b'v\n1\n2\n')
            self.assertNotIn('original/run.py',z.namelist())
    def test_duplicate(self):
        self.create()
        self.model.return_value=change(1)
        self.assertEqual(self.steps(3)['state'],'done')
        self.run.assert_called_once()
    def test_wait(self):
        self.create()
        self.choose.return_value=None,'waiting'
        self.assertEqual(self.steps(1)['state'],'waiting')
        self.assertFalse(a.tick())
        self.assertFalse(self.model.called)
        self.api('pause')
        self.assertFalse(a.tick())
        self.api('continue')
        self.choose.return_value='g',''
        self.model.side_effect=Exhausted('retry')
        self.steps(1)
        self.choose.return_value='o',''
        self.model.side_effect=None
        self.model.return_value=change(1)
        self.steps(1)
        self.assertEqual(self.model.call_args.args[0],'o')
        self.assertIn('g',self.choose.call_args.args[2])
    def test_gpt_off(self):
        self.create(prefer='o')
        with studio.db() as c:c.execute("insert or replace into preferences values('codexPaused',1)")
        self.choose.return_value='o',''
        self.steps(1)
        self.assertFalse(self.model.called)
        self.assertTrue(self.choose.call_args.args[-1])
    def test_pause(self):
        self.create()
        def pause(*args, **kwargs):
            self.api('pause')
            return change(1)
        self.model.side_effect=pause
        self.assertEqual(self.steps(1)['state'],'paused')
        self.assertFalse(a.tick())
        self.api('continue')
        self.steps(1)
        self.model.assert_called_once()
        self.api('stop')
        self.assertFalse(a.tick())
    def test_bad_paths(self):
        for name in ['../x.py','/x.py','file.exe','out/a.csv','C:/foo.py','a\\b.py','.env']:
            with self.assertRaises(ValueError):self.create(files={name:''})
    def test_bad_model(self):
        self.create()
        self.model.return_value='{"action":"run","changes":{"../x.py":"pass"},"reason":"ok"}'
        self.assertEqual(self.steps(1)['state'],'error')
        self.assertFalse(self.run.called)
    def test_plateau(self):
        self.create()
        self.model.side_effect=[change(i) for i in range(3)]
        self.run.side_effect=[output(i) for i in [3,2,1]]
        self.assertIn('未改善',self.steps(6)['report'])
    def test_reboot(self):
        self.create()
        with studio.db() as c:
            r=a.get(c,self.id)
            r['state']='busy'
            a.save(c,r)
        a.init()
        self.assertEqual(self.api()['state'],'paused')
    def test_container_args(self):
        compile(runner9.BOOT,'container','exec')

class ExecutionTests(unittest.TestCase):
    def test_fixture(self):
        # Only the packaged, fixed fixture runs outside Docker in this test.
        import subprocess,sys
        with tempfile.TemporaryDirectory() as td:
            code=runner9.BOOT.replace("'/tmp/work'",repr(str(pathlib.Path(td)/'work')))
            sample=pathlib.Path(__file__).parent/'example9'
            files={p.name:p.read_text(encoding='utf8') for p in sample.iterdir() if p.is_file()}
            p=subprocess.run([sys.executable,'-IB','-c',code],input=json.dumps([files,{}]),text=True,capture_output=True,timeout=10,check=True)
            result=json.loads(p.stdout)
            self.assertEqual(result['exit'],0)
            self.assertEqual(result['files']['score.csv'].strip(),'score\n2.0')
    @patch('lab.local_docker')
    @patch('subprocess.run')
    def test_docker_flags(self,proc,check):
        proc.return_value.returncode=0
        proc.return_value.stdout=json.dumps(output())
        runner9.run({'run.py':'pass'},'standard')
        cmd=proc.call_args.args[0]
        for arg in ('--read-only','--pull=never','--cap-drop=ALL','--network=none','--user=65534:65534'):
            self.assertIn(arg,cmd)
        self.assertNotIn('-v',cmd)
