import unittest,tempfile,pathlib,studio
from unittest.mock import patch
class Navigation(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p=patch.object(studio,'ROOT',pathlib.Path(t.name))
        p.start()
        self.addCleanup(p.stop)
        studio.init()
        self.x=studio.api(dict(action='projectSave',project=dict(idea='SUMO',jobs=[],cursor=0)))
        self.id=self.x['id']
        self.d=dict(action='job',config=dict(projectId=self.id,revision=1,phase=0,reviewMode='review',rounds='1',judge='o',topic='A',title='Q',roleo='',roleg='',objective='',om='',gm='gemini'))
    def read(self):
        return studio.api(dict(action='projectGet',id=self.id))
    def test_persist(self):
        self.x['cursor']=3
        studio.api(dict(action='projectSave',id=self.id,project=self.x))
        studio.init()
        self.assertEqual(self.read()['cursor'],3)
    def test_conflict(self):
        studio.api(self.d)
        with self.assertRaises(ValueError):studio.api(dict(action='projectSave',id=self.id,project=self.x))
    def test_queue(self):
        key=studio.api(self.d)
        self.d['config']['revision']=2
        with self.assertRaises(ValueError):studio.api(self.d)
        self.assertEqual(self.read()['jobs'][0]['id'],key)
    def test_review(self):
        studio.api(self.d)
        with patch.object(studio.accounts,'invoke',return_value='ok') as m:
            while studio.tick():pass
            self.assertIn('反例',m.call_args_list[2].args[2])
            self.assertIn('少數意見',m.call_args.args[2])
