import unittest,tempfile,pathlib,studio,routing,accounts
from unittest.mock import patch
class Routing(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for name,value in [('studio.ROOT',pathlib.Path(t.name)),('usage.snapshot',None),('studio.accounts.invoke',None)]:
            p=patch(name,value) if value else patch(name)
            setattr(self,name.split('.')[-1],p.start())
            self.addCleanup(p.stop)
        studio.init()
        self.invoke.return_value='summary'
        self.q={'o':{'rows':[dict(group='codex',left=0),dict(group='codex',left=50)]},'g':{'rows':[dict(group='Gemini Models',left=16),dict(group='Claude and GPT models',left=100)]}}
        self.snapshot.return_value=self.q
        self.x=dict(title='SUMO',topic='A',rounds=1,judge='o',roleo='A',roleg='B',objective='',om='',gm='gemini-test',route=True)
    def start(self):
        self.key=studio.api(dict(action='job',config=self.x))
    def job(self):return studio.api(dict(action='get',id=self.key))
    def test_fallback(self):
        self.start();studio.tick()
        self.assertEqual(self.job()['steps'][0]['provider'],'g')
        self.assertIn('角色 A',self.invoke.call_args.args[2])
    def test_wait(self):
        self.q['g']['rows'][0]['left']=0
        self.start();studio.tick()
        self.assertEqual(self.job()['state'],'waiting')
        self.assertFalse(studio.tick())
        self.invoke.assert_not_called()
        self.q['o']['rows'][0]['left']=30
        with patch('time.time',return_value=self.job()['retryAt']+1):studio.tick()
        self.assertEqual(self.job()['steps'][0]['provider'],'o')
    def test_unknown(self):
        self.snapshot.return_value={}
        self.start();studio.tick()
        self.assertEqual(self.job()['attempts'],0)
        studio.api(dict(action='pause',id=self.key))
        self.assertFalse(studio.tick())
    def test_third(self):
        self.x.update(third=True,cm='claude-test',rolec='C')
        self.q['g']['rows'][0]['left']=0
        self.start();studio.tick()
        self.assertEqual(self.job()['steps'][0]['provider'],'c')
    def test_quota_error(self):
        self.q['o']['rows'][0]['left']=42
        self.invoke.side_effect=[accounts.Exhausted('quota'),'ok']
        self.start();studio.tick();studio.tick()
        self.assertEqual(self.job()['steps'][0]['provider'],'g')
    def test_chain(self):
        project=studio.api(dict(action='projectSave',project=dict(idea='test',cursor=0,jobs=[],stages=[dict(done=k==1,history=[]) for k in range(11)])))
        self.x.update(projectId=project['id'],revision=1,phase=0,reviewMode='review',prompts={str(k):str(k) for k in range(11)})
        self.start()
        for k in range(50):self.assertTrue(studio.tick())
        self.assertFalse(studio.tick())
        self.assertEqual(self.job()['state'],'completed')
        self.assertIn('summary',self.invoke.call_args_list[5].args[2])
        p=studio.api(dict(action='projectGet',id=project['id']))
        self.assertEqual(p['cursor'],10)
        self.assertEqual(len(p['jobs']),10)
        self.assertTrue(all(s['done'] for s in p['stages']))
