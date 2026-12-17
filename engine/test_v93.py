import json,unittest,time,threading,tempfile,pathlib
from unittest.mock import patch
import agent9 as a,studio
from test_v9 import change,output

class StatusTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        for mock in (patch.object(studio,'ROOT',pathlib.Path(td.name)),patch('routing.choose',return_value=('g',''))):
            mock.start()
            self.addCleanup(mock.stop)
        studio.init()
        a.init()
        self.id=a.api(dict(action='new',mode='agent',goal='test',profile='standard',gm='gemini-test',files={}))['id']
    def read(self):
        return a.api(dict(action='get',id=self.id))
    def test_live(self):
        for target,answer,word in [('accounts.invoke',change(1),'Gemini'),('runner9.run',output(),'Docker')]:
            with self.subTest(target):
                entered=threading.Event()
                release=threading.Event()
                def block(*args):
                    entered.set()
                    release.wait(4)
                    return answer
                with patch(target,side_effect=block):
                    t=threading.Thread(target=a.tick)
                    t.start()
                    try:
                        self.assertTrue(entered.wait(3))
                        r=self.read()
                        self.assertEqual(r['state'],'busy')
                        self.assertIn(word,r['events'][-1]['title'])
                        self.assertEqual(r['calls'],1)
                        self.assertNotIn('files',r)
                    finally:release.set();t.join()
        with patch('accounts.invoke',return_value=json.dumps(dict(action='finish',reason='ok'))):a.tick()
        self.assertEqual(self.read()['state'],'done')
        self.assertTrue(any('Exit 0' in e['title'] for e in self.read()['events']))
    def test_wait(self):
        with patch('routing.choose',return_value=(None,'額度不足')):a.tick()
        r=self.read()
        self.assertGreater(r['due'],time.time())
        self.assertEqual(r['calls'],0)
        self.assertIn('額度',r['events'][-1]['title'])
    def test_no_run(self):
        with patch('accounts.invoke',return_value='{"action":"finish","reason":"more data"}'):a.tick()
        self.assertIn('沒有執行程式',self.read()['events'][-1]['title'])
    def test_error(self):
        with patch('accounts.invoke',side_effect=ValueError('login')):a.tick()
        self.assertIn('login',self.read()['events'][-1]['hint'])
    def test_old(self):
        with studio.db() as c:
            r=a.get(c,self.id)
            r.pop('events')
            a.save(c,r)
        a.init()
        self.assertEqual(self.read()['events'],[])
