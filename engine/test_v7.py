import unittest, tempfile, pathlib, base64, uuid
from unittest.mock import patch
import studio as s

class Studio(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p=patch.object(s,'ROOT',pathlib.Path(t.name))
        p.start()
        self.addCleanup(p.stop)
        s.init()
        self.job=dict(title='PPO',topic='SUMO',rounds='1',judge='o',objective='',roleo='',roleg='',om='',gm='gemini-test')
    def call(self,a,**kw):
        return s.api(dict(action=a,id=getattr(self,'key',''),**kw))
    def new(self):
        self.key=self.call('job',config=self.job)
    def experiment(self):
        self.key=self.call('experiment',config=dict(title='test',topic='A',params='{}',text='seed,baseline,candidate\n1,4,1\n2,3,2',direction='min'))
    def test_resume(self):
        self.new()
        with patch.object(s.accounts,'invoke',side_effect=['a','b','c','d','e']) as m:
            s.tick()
            s.init()
            self.assertFalse(s.tick())
            self.call('resume')
            while s.tick():pass
            self.assertEqual(m.call_count,5)
            self.assertIn('o：a',m.call_args_list[2].args[2])
            self.assertNotIn('o：c',m.call_args_list[3].args[2])
            self.assertEqual(self.call('get')['state'],'completed')
    def test_pause(self):
        self.new()
        with patch.object(s.accounts,'invoke',side_effect=lambda *args:self.call('pause') and 'ok'):s.tick()
        self.assertEqual(self.call('get')['state'],'paused')
        self.call('stop')
        self.assertFalse(s.tick())
    def test_failure(self):
        self.new()
        with patch.object(s.accounts,'invoke',side_effect=ValueError('error')):s.tick()
        self.assertEqual(self.call('list')[0]['state'],'failed')
        self.call('resume')
        self.assertEqual(self.call('get')['attempts'],1)
    def test_score(self):
        self.experiment()
        self.assertEqual(self.call('get')['stats']['mean'],2)
        with self.assertRaises(ValueError):self.call('review',items=[[2,'']]*5)
        self.call('review',items=[[2,'test']]*4+[[None,'']])
        self.call('review',items=[[2,'test']]*4+[[0,'missing']])
        self.assertEqual([r['score'] for r in self.call('get')['reviews']],[None,80])
    def test_binary(self):
        self.experiment()
        token=uuid.uuid4().hex
        for i in range(2):self.call('upload',name='../test',token=token,offset=i,data='YQ==',last=i==1)
        self.assertEqual(base64.b64decode(self.call('download',token=token,offset=0)),b'aa')
        self.experiment()
        with self.assertRaises(ValueError):self.call('download',token=token,offset=0)
