import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import accounts
import stream
from memory_client_config14 import config


class ProviderRuntimeTest(unittest.TestCase):
    def test_current_catalogue_and_same_tier_fallback(self):
        rows=b'gemini-4-hydrogen-high    Gemini 4 Hydrogen (High)\ngemini-4-hydrogen-low     Gemini 4 Hydrogen (Low)\n'
        with patch('accounts.resolve',return_value=('agy',['agy'],{})),patch('accounts.checked_run',
                return_value=subprocess.CompletedProcess([],0,rows,b'')) as call:
            self.assertEqual(accounts.agy_models(),['gemini-4-hydrogen-high','gemini-4-hydrogen-low'])
            self.assertEqual(accounts.available_model('g','gemini-4-neon-low'),'gemini-4-hydrogen-low')
            self.assertEqual(accounts.available_model('g','gemini-4-hydrogen-high'),'gemini-4-hydrogen-high')
            with self.assertRaises(ValueError):accounts.available_model('g','gemini-4-neon-xhigh')
            with self.assertRaises(ValueError):accounts.available_model('c','claude-opus-5-5-low')
            self.assertTrue(all(args.args[0]==['agy','models'] for args in call.call_args_list))

    def test_denied_even_with_success_and_text(self):
        result={'status':'SUCCESS','response':'claimed success','denied_actions':[{'action':'mcp'}]}
        with self.assertRaisesRegex(ValueError,'權限遭拒'):accounts.agy_result(result)
        def fake(cmd,**kwargs):
            out=b'Signed in as test@example.invalid (Google OAuth).' if 'login' in cmd else json.dumps({'event':'result','result':result}).encode()
            return subprocess.CompletedProcess(cmd,0,out,b'')
        with patch('accounts.resolve',return_value=('agy',['agy'],{})),patch('accounts.checked_run',side_effect=fake):
            with self.assertRaisesRegex(ValueError,'權限遭拒'):accounts.invoke('g','gemini-test','hello')
        cmd=[sys.executable,'-c','print('+repr(json.dumps({'event':'result','result':result}))+')']
        with self.assertRaisesRegex(ValueError,'權限遭拒'):stream.run(cmd,b'',os.getcwd(),os.environ,'g',lambda _:None)

    def test_config_keeps_virtualenv_path_and_scopes_approvals(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            interpreter=root/'venv'/'bin'/'python'
            interpreter.parent.mkdir(parents=True)
            interpreter.symlink_to(sys.executable)
            for sync in (False,True):
                result=config(root/'vault','acceptance-test',interpreter,auto_sync=sync)
                raw=tomllib.loads(result['codex_toml'])['mcp_servers']['duo-memory']
                self.assertEqual(raw['command'],str(interpreter))
                self.assertEqual('memory_handoff' in raw['tools'],not sync)
                self.assertEqual('memory_resume' in raw['tools'],not sync)
                self.assertIn('mcp(duo-memory/memory_read)',result['antigravity_allow_additions'])
                self.assertNotIn('mcp(*)',result['antigravity_allow_additions'])
                self.assertNotIn('review_proposal',raw['tools'])
