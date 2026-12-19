import accounts, unittest,subprocess
from unittest.mock import patch
class Test(unittest.TestCase):
    def test_variants(self):
        for provider,text,valid in [('o','Logged in with ChatGPT',True),('o','Logged in using ChatGPT',True),('o','Not logged in using ChatGPT',False),('g','Signed in as test@example.com (Google OAuth).',True),('g','Not signed in',False),('g','unknown',False)]:
            with patch('shutil.which',return_value='cli'),patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,b'',text.encode())):
                if valid:self.assertIn('通過',accounts.invoke(provider))
                else:self.assertRaises(ValueError,accounts.invoke,provider)
    def test_reasoning_effort_is_sent_to_codex_cli(self):
        def run(cmd,**kwargs):
            if 'login' in cmd:
                return subprocess.CompletedProcess(cmd,0,b'Logged in using ChatGPT',b'')
            self.assertIn('--model',cmd)
            self.assertEqual(cmd[cmd.index('--model')+1],'gpt-6.2-sol')
            self.assertEqual(cmd[cmd.index('-c')+1],'model_reasoning_effort="low"')
            return subprocess.CompletedProcess(cmd,0,b'OK',b'')
        with patch('shutil.which',return_value='codex'),patch('subprocess.run',side_effect=run):
            self.assertEqual(accounts.invoke('o','gpt-6.2-sol','plan',effort='low'),'OK')
        with self.assertRaises(ValueError):
            accounts.invoke('g','gemini','plan',effort='low')

    def test_model_timeout_classification(self):
        for phase,seconds in [('登入檢查',20),('回覆',accounts.CLI_TIMEOUT)]:
            def run(cmd,**kwargs):
                if 'login' in cmd and phase=='回覆':
                    return subprocess.CompletedProcess(cmd,0,b'Logged in using ChatGPT',b'')
                raise subprocess.TimeoutExpired(['secret-argv'],seconds,output=b'private text')
            with patch('shutil.which',return_value='codex'),patch('subprocess.run',side_effect=run):
                with self.assertRaises(accounts.ModelTimeout) as cause:
                    accounts.invoke('o','gpt-6.2-sol','plan',effort='low')
                self.assertEqual(cause.exception.phase,phase)
                self.assertEqual(cause.exception.seconds,seconds)
                self.assertNotIn('secret-argv',str(cause.exception))
                self.assertNotIn('private text',str(cause.exception))

    def test_cli(self):
        def run(cmd,**kw):
            self.assertNotIn('OPENAI_API_KEY',kw['env'])
            if 'login' in cmd:
                out=b'Logged in using ChatGPT' if cmd[0]=='codex' else b'Signed in as test@example.com (Google OAuth).'
            else:
                self.assertIn(b'question',kw['input'])
                out=b'OK' if cmd[0]=='codex' else b'{"event":"result","result":{"status":"SUCCESS","response":"OK"}}'
            return subprocess.CompletedProcess(cmd,0,out,b'')
        with patch.dict('os.environ',OPENAI_API_KEY='test'),patch('shutil.which',side_effect=lambda x:x),patch('subprocess.run',side_effect=run):
            for p in 'og':self.assertEqual(accounts.invoke(p,'gemini-test' if p=='g' else '','question'),'OK')
        with patch('shutil.which',return_value='codex'),patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,b'Logged in using API key',b'')):
            with self.assertRaises(ValueError):accounts.invoke('o','','question')

    def test_routing_cooldown_distinguished_from_quota(self):
        import routing, time
        snap={'g':{'rows':[{'group':'Gemini Models','bucket':'gemini-5h','left':99.0,'exhausted':False}]}}
        with patch('routing.usage.snapshot',return_value=snap):
            p,reason=routing.choose({'third':False,'disabled':['o']},'g',{'g':time.time()+120})
        self.assertIsNone(p)
        self.assertIn('冷卻中',reason)
        self.assertNotIn('暫無可用額度',reason)
if __name__=='__main__':unittest.main()
