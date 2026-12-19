import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import Duo
import chat_history
import memory14
import personal130
import studio
from test_chat_history import exported, send_zip


class MemoryTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(studio,'ROOT',Path(self.enterContext(tempfile.TemporaryDirectory()))))
        Duo.initialize_runtime()

    def action(self,action,scope='project',topic='sumo',**fields):
        return personal130.api(dict(action=action,scope=scope,topic=topic,**fields))

    def test_scope_revision_and_explicit_replacement(self):
        self.action('memory-save',key='Metric',body='左轉 95%',revision=0)
        self.action('memory-save',scope='global',key='語言',body='繁體中文',revision=0)
        with self.assertRaises(ValueError):
            self.action('memory-save',key='metric',body='90%',revision=0)
        self.action('memory-save',key='Metric',body='左轉 90%',revision=1)
        with studio.db() as c:
            same=personal130.context(c,'sumo','左轉')
            other=personal130.context(c,'robot','左轉')
            self.assertIn('左轉 90%',same)
            self.assertNotIn('95%',same)
            self.assertNotIn('左轉 90%',other)
            self.assertIn('繁體中文',other)
        self.action('memory-delete',key='Metric',revision=2)
        with self.assertRaises(ValueError):
            self.action('memory-save',key='Metric',body='stale',revision=2)
        with studio.db() as c:
            self.assertNotIn('90%',memory14.context(c,'sumo','左轉'))
        self.action('memory-save',key='Metric',body='新要求',revision=3)
        self.assertEqual(self.action('memory-list')[0]['revision'],4)

    def test_retrieve_old_conversation_deep_inside_long_message(self):
        target=exported('target','最早紀錄',1,'雜訊 '*800+' UNIQUE-VELOCITY 橫向速度 42 '+ '雜訊 '*300)
        send_zip([target]+[exported(str(i),'新紀錄',i+3,'不相關的訊息') for i in range(35)]
                 +[exported('private','保密','', 'UNIQUE-VELOCITY 其他專案秘密')])
        for key in ['target']+[str(i) for i in range(35)]:
            chat_history.api({'action':'link','topic':'sumo','id':key})
        chat_history.api({'action':'link','topic':'robot','id':'private'})
        with studio.db() as c:
            result=chat_history.context(c,'sumo','UNIQUE-VELOCITY 橫向速度')
            self.assertIn('橫向速度 42',result)
            self.assertIn('"id": "target"',result)
            self.assertNotIn('其他專案秘密',result)
            self.assertLess(len(result),6500)
        chat_history.api({'action':'unlink','topic':'sumo','id':'target'})
        with studio.db() as c:
            self.assertNotIn('橫向速度 42',chat_history.context(c,'sumo','橫向速度'))

    def test_source_retrieval_not_limited_to_latest_three(self):
        personal130.api({'action':'add_excerpt','topic':'sumo','url':'https://example.org/old',
                         'text':'雜訊 '*800+' DAgger 訓練證據 48123'})
        for i in range(8):
            personal130.api({'action':'add_excerpt','topic':'sumo','url':f'https://example.org/{i}','text':'unrelated'})
        with studio.db() as c:
            result=personal130.context(c,'sumo','DAgger 訓練證據')
            self.assertIn('訓練證據 48123',result)
            self.assertIn('example.org/old',result)
            self.assertNotIn('訓練證據 48123',personal130.context(c,'other','DAgger'))

    def test_topic_deletion_removes_project_memory_not_global(self):
        import sync114
        with studio.db() as c:
            sync114.seed(c,'sumo','交通研究','SUMO')
        self.action('memory-save',key='private',body='project info',revision=0)
        self.action('memory-save',scope='global',key='global',body='global info',revision=0)
        with studio.db() as c:
            original=sync114.read(c,'sumo')
            # Same mutation path as the browser's delete action.
            sync114.apply(c,{'id':'sumo','revision':original['revision'],'body':None})
        self.assertEqual(self.action('memory-list'),[])
        self.assertEqual(self.action('memory-list',scope='global')[0]['body'],'global info')

    def test_distinct_conflicts_preserved_and_closed_decision_not_reopened(self):
        send_zip([exported('a','SUMO history')])
        chat_history.api({'action':'link','topic':'sumo','id':'a'})
        with studio.db() as c:
            chat_history.flag_conflict(c,'sumo','門檻 95 還是 90？','90')
            chat_history.flag_conflict(c,'sumo','種子 10 還是 20？','20')
            self.assertEqual(len(chat_history.conflicts(c,'sumo')),2)
            self.assertEqual(chat_history.conflict(c,'sumo')['question'],'種子 10 還是 20？')
            chat_history.close_conflict(c,'sumo','種子 10 還是 20？','20')
            self.assertEqual(chat_history.conflict(c,'sumo')['question'],'門檻 95 還是 90？')
            self.assertIn('使用者已結案',chat_history.context(c,'sumo','種子'))
            with self.assertRaises(ValueError):
                chat_history.flag_conflict(c,'sumo','種子 10 還是 20？','10')

    def test_old_saved_outcome_retrieved_not_claimed_as_new_evidence(self):
        import agent9
        with studio.db() as c:
            for i in range(8):
                record=agent9.start({'topic':'sumo','goal':'DAgger baseline' if i==0 else 'Other goal',
                                     'mode':'agent','profile':'standard','managed':True,'prefer':'o'})
                record.update(state='done',conclusion={'summary':'paired success 7/16' if i==0 else 'ordinary result'})
                agent9.save(c,record)
            result=personal130.context(c,'sumo','DAgger baseline')
            self.assertIn('paired success 7/16',result)
            self.assertIn('summary-only',result)
            self.assertNotIn('recorded-validated-task',result)

    def test_zh_tw_bigram_fts5_rrf_and_chunking(self):
        import sqlite3
        c = sqlite3.connect(':memory:')
        memory14.init(c)
        memory14.api(c, {'action': 'memory-save', 'scope': 'global', 'key': '額度規則', 'body': '目前只開 Gemini 模型，GPT 暫時停用。', 'revision': 0})
        memory14.api(c, {'action': 'memory-save', 'scope': 'global', 'key': '網路設定', 'body': '家裡路由器 5GHz 頻段已鎖定固定頻道。', 'revision': 0})
        memory14.api(c, {'action': 'memory-save', 'scope': 'global', 'key': '終端指令', 'body': '所有 bash 與 PowerShell 指令禁止附帶 # 註解。', 'revision': 0})
        hits = memory14.search_fts(c, '', '額度')
        self.assertEqual(hits[0]['key'], '額度規則')
        hits_special = memory14.search_fts(c, '', 'C++ "額度" (5GHz)')
        self.assertTrue(len(hits_special) >= 1)
        long_zh = '第一段說明系統目標。' * 30 + '\n\n' + '第二段說明測試驗收標準。' * 30
        chunks = memory14.chunk_zh_tw(long_zh, max_chars=120, overlap=20)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(chunks[0][1].endswith('。'))
        c.close()
