import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import agent9
import outcome
import studio


class TopicExperiments(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        override = patch.object(studio,'ROOT',pathlib.Path(root.name))
        override.start()
        self.addCleanup(override.stop)
        studio.init()
        agent9.init()
        self.new = {'action':'new','mode':'agent','goal':'compare','profile':'standard',
                    'gm':'gemini-test','files':{'readme.md':'example'}}

    def test_queue_and_continue(self):
        first = agent9.api(dict(self.new,topic='topic-a'))
        second = agent9.api(dict(self.new,topic='topic-b'))
        rows = agent9.api({'action':'list','topic':'topic-a'})
        self.assertEqual([x['id'] for x in rows],[first['id']])
        with patch('routing.choose',return_value=('g','')), patch(
            'accounts.invoke', return_value='{"action":"finish","reason":"檢查結果","next":"核對種子"}'
        ):
            self.assertTrue(agent9.tick())
            self.assertTrue(agent9.tick())
        child = agent9.api(dict(self.new,topic='topic-a',parent=first['id'],files={}))
        self.assertEqual(child['topic'],'topic-a')
        with studio.db() as c:
            record=agent9.get(c,child['id'])
        self.assertEqual(record['files']['readme.md'],'example')
        self.assertIn('檢查結果',agent9.prompt(record))
        self.assertEqual(agent9.api({'action':'get','id':second['id']})['state'],'done')
        with self.assertRaisesRegex(ValueError,'目前主題'):
            agent9.api(dict(self.new,topic='topic-b', parent=first['id']))

    def test_legacy_assignment(self):
        legacy = agent9.api(self.new)
        self.assertEqual(len(agent9.api({'action':'unassigned'})),1)
        agent9.api({'action':'assign','topic':'my-topic','id':legacy['id']})
        self.assertEqual(agent9.api({'action':'unassigned'}),[])
        self.assertEqual(agent9.api({'action':'get','id':legacy['id']})['topic'],'my-topic')

    def test_legacy_plateau_report(self):
        record=agent9.start(self.new)
        record.update(state='done',report='連續兩次指標未改善，已停止。\nExit 0 noisy log',
                      history=[{'version':i,'exit':0,'score':n} for i,n in enumerate([.7,.66,.65625],1)])
        result=outcome.summarize(record)
        self.assertEqual(result['best'],{'run':1,'value':.7})
        self.assertEqual(result['scores'][-1]['value'],.65625)
        self.assertIn('未改善',result['reason'])
        self.assertNotIn('noisy log',json.dumps(result))

    def test_raw_newline_in_model_json(self):
        record=agent9.start(self.new)
        answer='{"action":"run","reason":"reproduce","changes":{"run.py":"x = 1\nprint(x)"}}'
        agent9.decide(record,answer,'g')
        self.assertEqual(record['files']['run.py'],'x = 1\nprint(x)')
        self.assertEqual(record['phase'],'run')

    def test_malformed_model_output_is_not_a_user_result(self):
        r = agent9.api(dict(self.new,topic='topic-a'))
        with patch('routing.choose',return_value=('g','')), patch(
            'accounts.invoke', return_value='{"action":"run","changes":'
        ):
            agent9.tick()
        result=agent9.api({'action':'get','id':r['id']})
        self.assertEqual(result['state'],'error')
        self.assertEqual(result['report'],'')
        self.assertFalse(result['outcome']['runs'])
