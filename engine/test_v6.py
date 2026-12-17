import unittest,usage,stream,engine,sys,os,tempfile,pathlib,json
from unittest.mock import patch
class Six(unittest.TestCase):
    def test_codex(self):
        d={'rateLimitsByLimitId':{'codex':{'primary':{'usedPercent':25,'windowDurationMins':300,'resetsAt':1900000000},'secondary':{'usedPercent':100}}}}
        rows=usage.codex_windows(d)
        self.assertEqual([r['left'] for r in rows],[75,0])
        self.assertEqual(rows[0]['reset'],1900000000000)
    def test_google(self):
        r=usage.google_windows({'groups':[{'modelGroup':'Gemini','limits':[{'window':'weekly','remainingFraction':0.7},{'window':'hourly','remainingPercent':0}]}]})
        self.assertEqual([x['left'] for x in r],[70,0]);self.assertEqual(r[0]['group'],'Gemini')
    def test_empty(self):
        self.assertEqual(usage.google_windows({'remaining':1}),[])
        self.assertEqual(usage.codex_windows({'rateLimits':{'primary':{'usedPercent':110}}}),[])
        self.assertEqual(usage.google_windows({'remainingCount':4})[0]['unit'],'次數／點數')
    def test_usage_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            f=pathlib.Path(temp,'dummy.py')
            f.write_text("""import json,sys
for line in sys.stdin:
 d=json.loads(line)
 if d['method']=='initialize':print(json.dumps({'id':1,'result':{}}),flush=True)
 elif d['method']=='account/rateLimits/read':
  print(json.dumps({'id':2,'result':{'rateLimits':{'primary':{'usedPercent':15}}}}),flush=True)
""")
            self.assertEqual(usage.rpc([sys.executable,str(f)],os.environ,temp)[0]['left'],85)
    def test_usage_text(self):
        self.assertEqual(usage.text_windows('Gemini 5h 54% 2h')[0]['left'],54)
    def test_terms(self):
        r=engine.retrieve({'q':'獎勵','notes':[dict(name='t',body='reward mismatch'),dict(name='x',body='hello')]})
        self.assertEqual([v['name'] for v in r],['t'])
    def test_token_stream(self):
        out=[]
        msg='\n'.join([json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'ok'}}),json.dumps({'type':'turn.completed','usage':{'input_tokens':30,'output_tokens':10,'cached_input_tokens':18}})])
        stream.run([sys.executable,'-c','import sys;sys.stdin.read();print('+repr(msg)+')'],b'x',os.getcwd(),os.environ,'o',out.append)
        self.assertEqual(out[-1],{'usage':{'input_tokens':30,'output_tokens':10}})
    def test_failure(self):
        with patch('accounts.resolve',side_effect=Exception('account@example.com')):
            self.assertNotIn('@',str(usage.fetch('g')))

class ScreenshotRegression(unittest.TestCase):
    def test_weekly(self):
        rows=usage.google_windows({'name':'usage','groups':[{'name':'Gemini','limits':[{'name':'Weekly Limit Remaining','remainingPercent':97.997,'resetTime':'2026-12-20T14:11:00Z'}]}]})
        self.assertEqual(rows[0]['group'],'Gemini')
        self.assertEqual(rows[0]['left'],97.997)
        self.assertIsInstance(rows[0]['reset'],int)
    def test_unknown(self):
        rows=usage.google_windows({'name':'usage','items':[{'name':'Five Hour Limit Remaining','remainingPercent':v} for v in (97.844,100)]})
        self.assertTrue(all(r['group'].startswith('未標示') for r in rows))
        self.assertNotEqual(rows[0]['group'],rows[1]['group'])
        self.assertIsNone(rows[1]['reset'])
    def test_independent(self):
        with patch.object(usage,'_cache',{}),patch.object(usage,'fetch',return_value={'rows':[]}) as mock:
            usage.snapshot('o');usage.snapshot('o')
            mock.assert_called_once_with('o')

class GroupContract(unittest.TestCase):
    def setUp(self):
        self.groups=[dict(name='Gemini Models',description='Models within this group: Gemini 4 Neon, Gemini 4 Carbon, Gemini 4 Hydrogen, Orchestrator (Neon), Orchestrator (Carbon), Orchestrator (Argon)',buckets=[dict(id='gemini-weekly',window='weekly',remaining_fraction=0.9799666404724121,reset_time='2026-12-20T14:11:00Z'),dict(id='gemini-5h',window='5h',remaining_fraction=0.9784417152404785,reset_time='2026-12-13T19:11:00Z')]),dict(name='Claude and GPT models',description='Models within this group: Claude Opus 5.5, Claude Sonnet 5.5',buckets=[dict(id='3p-weekly',window='weekly',remaining_fraction=1),dict(id='3p-5h',window='5h',remaining_fraction=1)])]
        self.data={'status':'SUCCESS','response':'98%','command':{'name':'usage','data':{'groups':self.groups}}}
    def test_precise(self):
        rows=usage.google_windows(self.data)
        self.assertEqual([r['left'] for r in rows],[97.997,97.844,100,100])
        self.assertEqual(len(rows[0]['members']),6)
        self.assertEqual(rows[2]['members'],['Claude Opus 5.5','Claude Sonnet 5.5'])
        self.assertIsNone(rows[3]['reset'])
    def test_reordered(self):
        self.groups.reverse()
        self.assertEqual(usage.google_windows(self.data)[0]['group'],'Claude and GPT models')
    def test_zero(self):
        self.groups[0]['buckets'][0]['remaining_fraction']=0
        self.assertEqual(usage.google_windows(self.data)[0]['left'],0)
