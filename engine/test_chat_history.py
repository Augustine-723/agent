import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import Duo
import agent118
import agent9
import chat_history
import studio


def exported(identity,title,updated=2,text='驗收門檻為 95%'):
    return {'id':identity,'title':title,'update_time':updated,'current_node':'answer','mapping':{
        'system':{'parent':None,'message':{'author':{'role':'system'},'content':{'parts':['私有系統文字']}}},
        'question':{'parent':'system','message':{'author':{'role':'user'},'content':{'parts':['SUMO 原始問題']}}},
        'old':{'parent':'question','message':{'author':{'role':'assistant'},'content':{'parts':['chat舊分支']}}},
        'answer':{'parent':'question','message':{'author':{'role':'assistant'},'content':{'parts':[text]}}},
    }}


def send_zip(*payloads):
    buffer=io.BytesIO()
    with ZipFile(buffer,'w') as archive:
        for index,value in enumerate(payloads):
            archive.writestr(f'data/conversations-{index:03}.json',json.dumps(value))
        archive.writestr('profile.json',json.dumps({'profile':'不匯入'}))
    data=buffer.getvalue()
    return chat_history.receive(io.BytesIO(data),len(data))


class ChatHistoryTest(unittest.TestCase):
    def setUp(self):
        directory=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(studio,'ROOT',Path(directory)))
        Duo.initialize_runtime()

    def link(self,topic,key):
        return chat_history.api({'action':'link','topic':topic,'id':key})

    def test_import_reuses_ids_and_only_links_context_to_selected_topic(self):
        self.assertEqual(send_zip([exported('a','交通專題')],[exported('b','課業紀錄')])['added'],2)
        self.assertEqual(send_zip([exported('a','交通專題')])['unchanged'],1)
        self.link('traffic','a')
        matches=chat_history.api({'action':'list','topic':'traffic','query':'95%'})
        self.assertEqual({item['id']:item['linked'] for item in matches['items']},{'a':True,'b':False})
        self.assertEqual(send_zip([exported('a','交通專題',3,'驗收門檻更新為 90%')])['updated'],1)
        self.assertEqual(send_zip([exported('a','過期',2)])['unchanged'],1)
        preview=chat_history.api({'action':'preview','topic':'traffic','id':'a'})
        self.assertEqual([item['text'] for item in preview['messages']],['SUMO 原始問題','驗收門檻更新為 90%'])
        with studio.db() as c:
            context=chat_history.context(c,'traffic')
            self.assertIn('90%',context)
            self.assertNotIn('課業紀錄',context)
            self.assertEqual(chat_history.context(c,'another'),'')
        chat_history.api({'action':'unlink','topic':'traffic','id':'a'})
        with studio.db() as c:
            self.assertEqual(chat_history.context(c,'traffic'),'')

    def test_import_auto_links_only_unique_project_title_and_respects_unlink(self):
        import sync114
        with studio.db() as c:
            sync114.seed(c,'sumo','交通號誌','SUMO')
            sync114.seed(c,'other','機器人','TurtleBot3')
        counts=send_zip([exported('a','SUMO 實驗'),exported('b','SUMO 與 TurtleBot3'),
                         exported('c','今日筆記')])
        self.assertEqual((counts['auto_linked'],counts['unclassified']),(1,2))
        with studio.db() as c:
            self.assertEqual(c.execute('SELECT topic,chat FROM chatgpt_topics').fetchall(),[('sumo','a')])
        chat_history.api({'action':'unlink','topic':'sumo','id':'a'})
        send_zip([exported('a','SUMO 實驗',3)])
        with studio.db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM chatgpt_topics').fetchone()[0],0)

    def test_invalid_shard_does_not_import_a_partial_archive(self):
        with self.assertRaisesRegex(ValueError,'對話清單'):
            send_zip([exported('a','交通專題')],{'profile':'unrelated'})
        self.assertEqual(chat_history.api({'action':'list','topic':'traffic'})['items'],[])

    def test_open_conflict_asks_again_until_user_closes_it(self):
        send_zip([exported('a','舊規格'),exported('b','新規格',3,'規格為 90%')])
        for key in ('a','b'):
            self.link('traffic',key)
        new=lambda:agent9.api({'action':'new','topic':'traffic','managed':True,'workflow':'duo-agent',
                               'goal':'驗證資料','gm':'gemini-test'})
        decision={'action':'clarify','history_conflict':True,'reason':'兩版門檻不同',
                  'question':'本次用 95% 還是 90%？','recommendation':'採用新規格 90%'}
        first=new()
        with patch('research11.workspace_source'),patch('research11.prompt_context',return_value=''),\
             patch('accounts.invoke',return_value='範圍摘要'),patch('accounts.invoke_fable',return_value=json.dumps(decision)):
            agent9.tick(first['id'])
            agent9.tick(first['id'])
            first=agent9.api({'action':'get','id':first['id']})
            question=first['assistant']['question']['id']
            agent9.api({'action':'answer','id':first['id'],'question_id':question,'answer':'本次用 95%'})
            agent9.api({'action':'stop','id':first['id']})
            second=new()
            agent9.tick(second['id'])
            agent9.tick(second['id'])
        second=agent9.api({'action':'get','id':second['id']})
        self.assertEqual(second['state'],'waiting_user')
        self.assertEqual(second['assistant']['question']['text'],decision['question'])
        agent9.api({'action':'answer','id':second['id'],'question_id':second['assistant']['question']['id'],
                    'answer':'結案採用 90%','close_history_conflict':True})
        with studio.db() as c:
            self.assertEqual(chat_history.conflict(c,'traffic')['resolution'],'結案採用 90%')
            self.assertIn('使用者已結案',chat_history.context(c,'traffic'))


if __name__=='__main__':
    unittest.main()
