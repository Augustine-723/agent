import pathlib
import tempfile
import unittest
from unittest.mock import patch

import agent9
import studio


class TopicRemoval(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=patch.object(studio,'ROOT',pathlib.Path(folder.name))
        root.start()
        self.addCleanup(root.stop)
        studio.init()
        agent9.init()

    def experiment(self,topic):
        return agent9.api(dict(action='new',topic=topic,mode='agent',goal='study',
                               profile='standard',gm='gemini-test',files={}))['id']

    def test_preserve_and_reassign_only_selected_topic(self):
        first=self.experiment('first')
        second=self.experiment('second')
        self.assertEqual(agent9.api(dict(action='release-topic',topic='first')),1)
        released=agent9.api(dict(action='get',id=first))
        self.assertIsNone(released['topic'])
        self.assertEqual(released['state'],'queued')
        self.assertEqual([r['id'] for r in agent9.api(dict(action='unassigned'))],[first])
        self.assertEqual(agent9.api(dict(action='get',id=second))['topic'],'second')
        self.assertEqual(agent9.api(dict(action='assign',id=first,topic='new'))['topic'],'new')

    def test_worker_does_not_restore_removed_topic(self):
        ident=self.experiment('first')

        def complete(*args):
            self.assertEqual(agent9.api(dict(action='release-topic',topic='first')),1)
            return '{"action":"finish","reason":"done"}'

        with patch('routing.choose',return_value=('g','')),patch('accounts.invoke',side_effect=complete):
            self.assertTrue(agent9.tick())
        result=agent9.api(dict(action='get',id=ident))
        self.assertIsNone(result['topic'])
        self.assertEqual(result['state'],'done')
        self.assertEqual(result['report'],'done')
