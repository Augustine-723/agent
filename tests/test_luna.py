import os
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import call, patch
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
        with patch.dict(os.environ,{'DUO_LUNA_ENABLED':'1','DUO_LUNA_CHANNEL_ID':'32','DUO_LUNA_PORT':'18748'}),patch('duoctl.run',side_effect=lambda args, **kwargs: [event] if args[0]=='notices' else {'acknowledged':True}) as cli:
            self.assertEqual(await luna_duo.poll(bot),1)
            self.assertEqual(await luna_duo.poll(bot),1)
            self.assertEqual(len(messages),1)
            self.assertIn('[duo:'+event['id']+']',messages[0].content)
            self.assertEqual(cli.call_args_list, [
                call(['notices'],base='http://127.0.0.1:18748'),
                call(['ack-notice',event['id']],base='http://127.0.0.1:18748'),
            ]*2)

    async def test_invalid_port_never_reads_or_sends(self):
        with patch.dict(os.environ,{'DUO_LUNA_ENABLED':'1','DUO_LUNA_PORT':'https://example.com'}),patch('duoctl.run') as cli:
            with self.assertRaises(ValueError):
                await luna_duo.poll(None)
            cli.assert_not_called()

    async def test_public_channel_never_reads_or_sends(self):
        channel=NS(guild=NS(default_role=object()),permissions_for=lambda role:NS(view_channel=True))
        bot=NS(get_channel=lambda key:channel)
        with patch.dict(os.environ,{'DUO_LUNA_ENABLED':'1','DUO_LUNA_CHANNEL_ID':'32','DUO_LUNA_PORT':'18748'}),patch('duoctl.run') as cli:
            with self.assertRaises(ValueError):
                await luna_duo.poll(bot)
            cli.assert_not_called()

    async def test_blocked_only_filter_and_plain_language_format(self):
        events=[
            {'id':'1'*32,'state':'done','job':'c'*32,'detail':'done'},
            {'id':'2'*32,'state':'blocked','job':'5e77fd5c9999','goal':'跑 8591 監控','plain_reason':'目前使用的 AI 帳號額度用完了，等額度重置或換另一個還有額度的模型就能繼續。'},
        ]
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
        with patch.dict(os.environ,{'DUO_LUNA_ENABLED':'1','DUO_LUNA_CHANNEL_ID':'32','DUO_LUNA_PORT':'18748','DUO_LUNA_STATES':'blocked'}),patch('duoctl.run',side_effect=lambda args, **kwargs: events if args[0]=='notices' else {'acknowledged':True}):
            self.assertEqual(await luna_duo.poll(bot),1)
            self.assertEqual(len(messages),1)
            self.assertIn('工作卡住了',messages[0].content)
            self.assertIn('額度用完了',messages[0].content)
            self.assertIn('[duo:'+'2'*32+']',messages[0].content)
