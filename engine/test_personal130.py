import base64
import io
import json
import time
import zipfile
from unittest.mock import patch
from pathlib import Path
import tempfile
import unittest

import Duo
import agent9
import personal130 as personal
import studio


class PersonalAssistantTest(unittest.TestCase):
    def setUp(self):
        folder=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(studio,'ROOT',Path(folder)))
        Duo.initialize_runtime()

    def test_learns_repeated_preferences_across_topics(self):
        with studio.db() as connection:
            personal.observe(connection,'這次，請用英文回答')
            personal.observe(connection,'請用繁體中文回答')
            self.assertEqual(personal.preferences(connection),[])
            personal.observe(connection,'請用繁體中文回答')
            personal.observe(connection,'以後請先給結論')
            personal.observe(connection,'請記住，詳細解釋')
            self.assertIn('繁體中文',personal.context(connection,'topic-a'))
            self.assertIn('先給結論',personal.context(connection,'topic-b'))
            self.assertIn('詳細解釋',personal.context(connection,'topic-b'))
        personal.api({'action':'forget','id':'language'})
        with studio.db() as connection:
            self.assertNotIn('繁體中文',personal.context(connection,'topic-b'))

    def test_topic_sources_and_agenda_do_not_leak(self):
        mail=b'From: a@example.net\nSubject: Reply about the lab\n\nPRIVATE-TOPIC-BODY\n'
        imported=personal.import_source('course','mail.eml',mail)
        self.assertEqual(imported,{'count':1,'skipped':0})
        self.assertEqual(personal.import_source('course','mail.eml',mail)['count'],0)
        calendar=('BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:one\r\nSUMMARY:Deadline\r\n'
                  'DTSTART;TZID=Asia/Taipei:20270131T130000\r\nEND:VEVENT\r\n'
                  'BEGIN:VEVENT\r\nUID:weekly\r\nSUMMARY:Recurring\r\nDTSTART:20270130T141500Z\r\n'
                  'RRULE:FREQ=WEEKLY\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n').encode()
        self.assertEqual(personal.import_source('course','tasks.ics',calendar),{'count':1,'skipped':1})
        personal.api({'action':'add_excerpt','topic':'course','url':'https://example.net/reading','text':'PRIVATE-ARTICLE'})
        events=personal.api({'action':'topic','topic':'course'})['agenda']
        self.assertEqual(events[0]['due'],personal.normalize_datetime('2027-01-31T05:00:00+00:00'))
        with studio.db() as connection:
            self.assertIn('PRIVATE-TOPIC-BODY',personal.context(connection,'course'))
            self.assertIn('PRIVATE-ARTICLE',personal.context(connection,'course'))
            self.assertNotIn('PRIVATE-TOPIC-BODY',personal.context(connection,'other'))
            self.assertNotIn('PRIVATE-ARTICLE',personal.context(connection,'other'))

    def test_task_notices_and_due_reminders_are_durable_and_deduplicated(self):
        now=int(time.time())
        with studio.db() as connection:
            connection.execute('INSERT INTO duo_agenda VALUES(?,?,?,?,?,?)',
                               ('one','course','Due soon',now+3600,'todo',0))
            personal.refresh_due(connection,now)
            personal.refresh_due(connection,now)
        job=agent9.api({'action':'new','topic':'course','managed':True,'workflow':'duo-agent','goal':'整理結果'})
        with studio.db() as connection:
            record=agent9.get(connection,job['id'])
            for status in ('waiting_user','waiting_user','blocked','done'):
                record.update(state=status)
                agent9.save(connection,record)
        inbox=personal.api({'action':'inbox'})
        self.assertEqual(inbox['unread'],4)
        self.assertEqual({item['title'] for item in inbox['items']},
                         {'24 小時內到期','等待你的決定','工作遇到阻塞','工作已完成'})
        personal.api({'action':'seen','id':inbox['items'][0]['id']})
        self.assertEqual(personal.api({'action':'inbox'})['unread'],3)

    def test_draft_workflow_reviews_without_workspace_or_process(self):
        topic='course'
        personal.import_source(topic,'mail.eml',b'Subject: Lab\n\nSOURCE-CONTENT\n')
        job=agent9.api({'action':'new','topic':topic,'managed':True,'workflow':'duo-agent','goal':'準備回覆草稿'})
        plan={'action':'plan','reason':'回覆信件','instructions':'依信件回覆','verify':'核對內容',
              'target_files':[],'verify_commands':[],'deliverable':'draft'}
        draft={'action':'draft','reason':'依匯入信件','text':'您好，實驗紀錄會於週一整理。'}
        rejected={'approved':False,'feedback':'補上下一步'}
        accepted={'approved':True,'feedback':'已核對信件內容與下一步'}
        with (patch('accounts.invoke',side_effect=['已匯入信件',json.dumps(draft),json.dumps(draft)]) as invoke,
              patch('accounts.invoke_fable',side_effect=map(json.dumps,[plan,rejected,accepted])),
              patch('controller117.register') as subprocess_registration):
            for _ in range(6):
                agent9.tick(job['id'])
            self.assertIn('SOURCE-CONTENT',invoke.call_args.args[2])
            self.assertIn(rejected['feedback'],invoke.call_args.args[2])
            subprocess_registration.assert_not_called()
        result=agent9.api({'action':'get','id':job['id']})
        self.assertEqual(result['state'],'done')
        self.assertIsNone(result['experiment'])
        self.assertEqual([item['approved'] for item in result['assistant']['attempts']],[False,True])
        encoded=agent9.api({'action':'export','id':job['id']})
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(encoded))) as archive:
            self.assertEqual(archive.read('approved-draft.md').decode(),draft['text'])


if __name__=='__main__':
    unittest.main()
