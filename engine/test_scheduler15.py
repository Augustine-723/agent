import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent9
import duoctl
import personal130
import scheduler15
import studio


class Scheduler15Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.orig_root = studio.ROOT
        studio.ROOT = self.root / 'state'
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        studio.init()
        with studio.db() as c:
            personal130.init(c)
            scheduler15.init(c)

    def tearDown(self):
        studio.ROOT = self.orig_root
        self.tmp.cleanup()

    def _outbox(self):
        with studio.db() as c:
            return c.execute('SELECT id, topic, job, state FROM duo_luna_outbox ORDER BY rowid').fetchall()

    def test_crud_and_validation(self):
        item = scheduler15.upsert('quota-watch', 'quota_monitor', 'system', interval_s=900, config={'providers': ['o', 'g']})
        self.assertEqual(item['id'], 'quota-watch')
        self.assertTrue(item['enabled'])
        self.assertEqual(len(scheduler15.list_schedules()), 1)

        disabled = scheduler15.set_enabled('quota-watch', False)
        self.assertFalse(disabled['enabled'])
        res = scheduler15.run_one('quota-watch')
        self.assertEqual(res['status'], 'skipped')

        scheduler15.remove('quota-watch')
        self.assertEqual(scheduler15.list_schedules(), [])

        with self.assertRaises(ValueError):
            scheduler15.upsert('bad id!', 'quota_monitor', 'system', interval_s=900)
        with self.assertRaises(ValueError):
            scheduler15.upsert('too-fast', 'quota_monitor', 'system', interval_s=10)
        with self.assertRaises(ValueError):
            scheduler15.upsert('bad-daily', 'collection', 'twse', daily_at='25:99', config={'tool': 'fetch.twse'})

    def test_quota_monitor_notifies_only_on_transition_and_is_idempotent(self):
        scheduler15.upsert('quota-watch', 'quota_monitor', 'system', interval_s=900, config={'providers': ['o', 'g']})
        t0 = 1800000000.0
        exhausted_state = {
            'o': {'rows': [{'left': 50.0, 'exhausted': False}], 'status': '已更新'},
            'g': {'rows': [{'left': 0.0, 'exhausted': True}], 'status': '已更新'},
        }
        with patch('usage.fetch', side_effect=lambda p: exhausted_state[p]):
            r1 = scheduler15.tick(now=t0)
            self.assertEqual(r1['executed'], 1)
            self.assertFalse(r1['results'][0]['changed'])
            self.assertIsNone(r1['results'][0]['notice_id'])
            self.assertEqual(self._outbox(), [])

            # Same slot -> duplicate skipped
            r_dup = scheduler15.tick(now=t0 + 30)
            self.assertEqual(r_dup['executed'], 0)

        # Next slot: Gemini recovers -> changed=True & emits LUNA notice
        recovered_state = {
            'o': {'rows': [{'left': 50.0, 'exhausted': False}], 'status': '已更新'},
            'g': {'rows': [{'left': 100.0, 'exhausted': False}], 'status': '已更新'},
        }
        with patch('usage.fetch', side_effect=lambda p: recovered_state[p]):
            r2 = scheduler15.tick(now=t0 + 900)
            self.assertEqual(r2['executed'], 1)
            self.assertTrue(r2['results'][0]['changed'])
            self.assertIsNotNone(r2['results'][0]['notice_id'])
            outbox = self._outbox()
            self.assertEqual(len(outbox), 1)
            self.assertEqual(outbox[0][3], 'done')

            # Next slot still recovered -> no duplicate spam
            r3 = scheduler15.tick(now=t0 + 1800)
            self.assertEqual(r3['executed'], 1)
            self.assertFalse(r3['results'][0]['changed'])
            self.assertEqual(len(self._outbox()), 1)

    def test_ci_watch_emits_on_fail_and_recovery(self):
        scheduler15.upsert('ci-agent', 'ci_watch', 'agent', interval_s=3600, config={
            'task': 't1', 'pr': 1, 'base_branch': 'main', 'required': ['unit'],
        })
        t0 = 1800000000.0
        with patch('ci14.refresh', return_value={'head': 'aaa', 'status': 'FAIL', 'failed': ['unit']}):
            r1 = scheduler15.tick(now=t0)
            self.assertEqual(r1['executed'], 1)
            self.assertEqual(self._outbox()[-1][3], 'error')

        with patch('ci14.refresh', return_value={'head': 'bbb', 'status': 'CI_PASS', 'failed': []}):
            r2 = scheduler15.tick(now=t0 + 3600)
            self.assertEqual(r2['executed'], 1)
            self.assertEqual(self._outbox()[-1][3], 'done')

    def test_training_monitor_detects_stall_and_completion(self):
        scheduler15.upsert('train-watch', 'training_monitor', 'sumo', interval_s=600, config={'stall_seconds': 300})
        old_ms = int((time.time() - 1000) * 1000)
        with studio.db() as c:
            agent9.init(c)
            rec = agent9.start({'topic': 'sumo', 'goal': 'train', 'mode': 'agent', 'profile': 'standard', 'managed': True})
            rec.update(state='busy', created=old_ms, events=[{'at': old_ms, 'title': 'running'}])
            agent9.save(c, rec)

        r1 = scheduler15.run_one('train-watch', slot='s1')
        self.assertEqual(r1['status'], 'ok')
        self.assertIn('逾時無進展', r1['summary'])
        self.assertEqual(self._outbox()[-1][3], 'blocked')

        with studio.db() as c:
            rec['state'] = 'done'
            agent9.save(c, rec)

        r2 = scheduler15.run_one('train-watch', slot='s2')
        self.assertTrue(r2['changed'])
        self.assertEqual(self._outbox()[-1][3], 'done')

    def test_collection_delegates_with_deterministic_slot(self):
        scheduler15.upsert('twse-daily', 'collection', 'collection', daily_at='19:45',
                           config={'tool': 'fetch.twse-announcements'})
        with patch('collection14.enqueue', return_value={'id': 'c' * 32, 'state': 'queued'}) as enq:
            r = scheduler15.run_one('twse-daily', slot='20261219T1945')
        self.assertEqual(r['status'], 'ok')
        enq.assert_called_once_with('collection', 'fetch.twse-announcements', '20261219T1945')

    def test_auto_pause_after_consecutive_failures(self):
        scheduler15.upsert('flaky', 'quota_monitor', 'system', interval_s=60, max_failures=2, config={'providers': ['o']})
        with patch('usage.fetch', side_effect=RuntimeError('cli down')):
            r1 = scheduler15.run_one('flaky', slot='f1')
            self.assertFalse(r1['auto_paused'])
            self.assertTrue(scheduler15.get_schedule('flaky')['enabled'])
            r2 = scheduler15.run_one('flaky', slot='f2')
            self.assertTrue(r2['auto_paused'])
            self.assertFalse(scheduler15.get_schedule('flaky')['enabled'])
            self.assertEqual(self._outbox()[-1][3], 'blocked')

        # Re-enabling resets failure counter
        re = scheduler15.set_enabled('flaky', True)
        self.assertEqual(re['state']['consecutive_failures'], 0)

    def test_duoctl_schedule_cli_end_to_end(self):
        added = duoctl.run(['schedule-add', 'q1', 'quota_monitor', 'system', '--interval', '900',
                            '--config', '{"providers":["o"]}'])
        self.assertEqual(added['id'], 'q1')
        listed = duoctl.run(['schedule-list'])
        self.assertEqual([x['id'] for x in listed], ['q1'])
        with patch('usage.fetch', return_value={'rows': [{'left': 80.0, 'exhausted': False}], 'status': '已更新'}):
            ran = duoctl.run(['schedule-run', 'q1'])
        self.assertEqual(ran['status'], 'ok')
        hist = duoctl.run(['schedule-history', '--id', 'q1'])
        self.assertEqual(len(hist), 1)
        duoctl.run(['schedule-toggle', 'q1', 'disable'])
        self.assertFalse(scheduler15.get_schedule('q1')['enabled'])
        duoctl.run(['schedule-remove', 'q1'])
        self.assertEqual(duoctl.run(['schedule-list']), [])


if __name__ == '__main__':
    unittest.main()
