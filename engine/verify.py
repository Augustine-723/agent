import lab,unittest,subprocess,sys,json
from unittest.mock import patch
class Check(unittest.TestCase):
    def test_csv(self):
        self.assertIn('平均 -1，',lab.paired('seed,baseline,candidate\n1,10,8\n2,12,11\n3,8,8'))
        for text in ('a,1,2\na,1,2','a,NaN,1\nb,2,3','a,1,2'):
            with self.assertRaises(ValueError):lab.paired('seed,baseline,candidate\n'+text)
    def test_lookup(self):
        with patch('lab.read',return_value='x=2') as f:
            self.assertIn('L1 x=2',lab.research(dict(kind='github',query='https://github.com/test/demo/blob/main/code.py')))
            f.assert_called_once_with('https://raw.githubusercontent.com/test/demo/main/code.py')
            with self.assertRaises(ValueError):lab.research(dict(kind='github',query='https://other.example/a/b/blob/c/d'))
        with patch('lab.read',return_value=json.dumps({'message':{'DOI':'10.1234/test','title':['sample']}})):
            self.assertIn('登錄相符',lab.research(dict(kind='paper',query='10.1234/test')))
    def test_runner(self):
        with patch('lab.subprocess.check_output',return_value=b'unix:///var/run/docker.sock'), patch('lab.shutil.which',return_value='docker'), patch('lab.subprocess.run',return_value=subprocess.CompletedProcess([],0,b'',b'')) as f:
            lab.run_python(dict(code='x=1',tests='assert x==1'))
            command=f.call_args.args[0]
            self.assertIn('--network=none',command)
            self.assertIn('--read-only',command)
            self.assertNotIn('-v',command)
        for test,expected in [('assert x==1',0),('assert x==2',1),('print("x"*15000)',99)]:
            r=subprocess.run([sys.executable,'-IB','-c',command[-1]],input=json.dumps(['x=1',test]).encode(),capture_output=True,timeout=5)
            self.assertEqual(r.returncode,expected,r.stderr)
if __name__=='__main__':unittest.main()
