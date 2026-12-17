import os
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'integrations'))
import luna_duo


class LunaTest(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_never_reads_or_sends(self):
        with patch.dict(os.environ,{'DUO_LUNA_ENABLED':'0'}),patch('duoctl.run') as cli:
            self.assertEqual(await luna_duo.poll(None),0)
            cli.assert_not_called()

    async def test_private_channel_event_retry_uses_same_marker(self):
        event={'id':'a'*32,'state':'done','job':'b'*32}
        messages=[]
        bot=NS(user=NS(id=10))
        class Channel:
            guild=NS(default_role=object())
            def permissions_for(self,role): return NS(view_channel=False)
            async def history(self,limit):
                for message in messages: yield message
            async def send(self,text):
                messages.append(NS(author=bot.user,content=text))
        bot.get_channel=lambda key:Channel()
        with patch.dict(os.environ,{'DUO_LUNA_ENABLED':'1','DUO_LUNA_CHANNEL_ID':'32'}),patch('duoctl.run',side_effect=lambda args: [event] if args[0]=='notices' else {'acknowledged':True}) as cli:
            self.assertEqual(await luna_duo.poll(bot),1)
            self.assertEqual(await luna_duo.poll(bot),1)
            self.assertEqual(len(messages),1)
            self.assertIn('[duo:'+event['id']+']',messages[0].content)
            self.assertEqual(cli.call_count,4)
