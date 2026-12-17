from unittest import TestCase
from unittest.mock import patch
import research,json
class V5(TestCase):
    def test_diff(self):
        x=dict(query='https://github.com/demo/proj',base='main',ref='feat/a')
        with patch('lab.read',side_effect=[json.dumps({'sha':'a'*40}),json.dumps({'sha':'b'*40}),json.dumps({'files':[dict(filename='a.py',additions=1,deletions=0,status='added',patch='+a=1'),dict(filename='.env')]})]) as f:
            text=research.compare(x)
            self.assertIn('feat%2Fa',f.call_args_list[1].args[0])
            self.assertIn('a'*40+'...'+'b'*40,f.call_args_list[2].args[0])
            self.assertIn('+a=1',text);self.assertNotIn('.env',text)
    def test_diff_invalid(self):
        with self.assertRaises(ValueError):research.compare(dict(query='https://example.org/test/x',base='main',ref='bad'))
    def test_chart(self):
        d=dict(text='seed,baseline,candidate\na,10,7\nb,9,10')
        result=research.dashboard(d)
        self.assertEqual(result['data'],[['a',3],['b',-1]])
        self.assertEqual(result['mean'],1)
        self.assertEqual(research.dashboard(dict(d,direction='max'))['mean'],-1)
    def test_limit(self):
        r=research.dashboard(dict(text='seed,baseline,candidate\n'+'\n'.join(f'{i},10,9' for i in range(60))))
        self.assertEqual((r['n'],r['wins'],len(r['data'])),(60,60,40))
