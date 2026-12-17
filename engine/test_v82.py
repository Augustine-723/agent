import pathlib,tempfile,unittest,studio
from unittest.mock import patch

class Manual(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p=patch.object(studio,'ROOT',pathlib.Path(t.name))
        p.start()
        self.addCleanup(p.stop)
        studio.init()
        self.x=dict(title='test',topic='SUMO',route=True,rounds=1,judge='o',roleo='O',roleg='G',rolec='C',objective='',om='',gm='gemini-test',cm='claude-test',third=True)
    def setoff(self,value=True):
        studio.api(dict(action='setPolicy',paused=value))
    def job(self):
        return studio.api(dict(action='job',config=self.x))
    def test_persist(self):
        self.setoff();studio.init()
        with self.assertRaises(ValueError):studio.guard('o')
        studio.guard('g')
        self.setoff(False);studio.guard('o')
    def test_new(self):
        self.setoff()
        key=self.job()
        r=studio.api(dict(action='get',id=key))
        self.assertEqual(''.join(t[0] for t in r['plan']),'gcgcg')
    def test_existing(self):
        key=self.job()
        self.setoff()
        with patch('usage.snapshot',return_value={'o':{'rows':[dict(group='codex',left=93)]},'g':{'rows':[dict(group='Gemini',left=0)]}}),patch('accounts.invoke') as invoke:
            studio.tick()
            invoke.assert_not_called()
            self.assertEqual(studio.api(dict(action='get',id=key))['state'],'waiting')
            self.setoff(False);invoke.return_value='ok'
            studio.tick()
            self.assertEqual(invoke.call_args.args[0],'o')
    def test_substitute(self):
        self.job();self.setoff()
        with patch('usage.snapshot',return_value={'g':{'rows':[dict(group='Gemini',left=10)]}}),patch('accounts.invoke',return_value='ok') as invoke:
            for _ in range(7):studio.tick()
            self.assertEqual([a.args[0] for a in invoke.call_args_list],['g']*7)
