"""Focused unit tests for fail-closed recovery planning in dual_host15."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agent9
import dual_host15 as controller
import dual_worker15 as worker
import studio


class DualHostRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.old_root = studio.ROOT
        studio.ROOT = self.root / 'state'
        self.addCleanup(setattr, studio, 'ROOT', self.old_root)
        studio.init()
        agent9.init()
        self.work = self.root / 'workspace'
        self.work.mkdir()
        self.host = {
            'transport': 'local',
            'python': sys.executable,
            'worker': str(Path(worker.__file__).resolve()),
            'workdir': str(self.work),
            'gpu': {'enabled': False, 'device_id': '0', 'max_concurrent_jobs': 1},
            'role_tags': ['learner', 'eval'],
        }
        self.remote = {
            **self.host,
            'transport': 'ssh',
            'ssh_alias': 'gpu-worker',
            'gpu': {**self.host['gpu'], 'enabled': True},
        }
        self.profile = {
            'topic': 'topic',
            'role': 'learner',
            'gpu': True,
            'argv_by_host': {
                'host_a': [sys.executable, 'train.py'],
                'host_b': [sys.executable, 'train.py'],
            },
            'timeout_s': 10,
            'artifacts': ['metrics.json'],
            'summary': 'metrics.json',
        }
        self.cfg = {
            'schema_version': 1,
            'hosts': {'host_a': self.host, 'host_b': self.remote},
            'profiles': {'train': self.profile},
        }
        (studio.ROOT / 'dual_hosts.json').write_text(json.dumps(self.cfg))

    def test_unfenced_disconnect_blocks_and_reconcile_keeps_unknown(self):
        plan = controller.choose_host_recovery(
            {'run_id': 'r1'},
            failure_kind='disconnect',
            attempts=0,
            retry_limit=2,
            host_available=False,
            fenced=False,
        )
        self.assertEqual(plan['strategy'], 'explicit_block')
        self.assertEqual(plan['reason'], 'duplicate_side_effect_risk_unfenced')
        self.assertFalse(plan['fenced'])

        # Ambiguous launch error leaves run safely fenced as UNKNOWN.
        with patch.object(controller, 'call', side_effect=subprocess.TimeoutExpired('ssh', 1)):
            controller.dispatch('run1', 'train')
        self.assertEqual(controller.rows()[0]['state'], 'UNKNOWN')

        # Unfenced status parse error during reconcile stays UNKNOWN and reports explicit_block.
        with patch.object(controller, 'call', side_effect=ValueError('bad json')):
            result = controller.reconcile('run1')
        self.assertEqual(result['action'], 'still_unknown')
        self.assertEqual(result['state'], 'UNKNOWN')
        self.assertEqual(result['recovery']['strategy'], 'explicit_block')
        self.assertEqual(controller.rows()[0]['state'], 'UNKNOWN')

    def test_fenced_disconnect_with_alt_host_ready_reassigns_host(self):
        plan = controller.choose_host_recovery(
            {'run_id': 'r2', 'idempotent': True},
            failure_kind='disconnect',
            attempts=0,
            retry_limit=2,
            host_available=False,
            alt_host_ready=True,
            fenced=True,
        )
        self.assertEqual(plan['strategy'], 'reassign_host')
        self.assertEqual(plan['reason'], 'fenced_failover_to_ready_host')

    def test_verified_checkpoint_resumes(self):
        plan = controller.choose_host_recovery(
            {'run_id': 'r3'},
            failure_kind='crash',
            attempts=0,
            retry_limit=2,
            checkpoint_verified=True,
            idempotent=False,
            host_available=True,
            fenced=True,
        )
        self.assertEqual(plan['strategy'], 'resume_checkpoint')
        self.assertEqual(plan['reason'], 'identity_bound_checkpoint_verified')

    def test_retry_limit_exhausted_blocks(self):
        plan = controller.choose_host_recovery(
            {'run_id': 'r4', 'idempotent': True},
            failure_kind='disconnect',
            attempts=3,
            retry_limit=2,
            checkpoint_verified=True,
            host_available=False,
            alt_host_ready=True,
            fenced=True,
        )
        self.assertEqual(plan['strategy'], 'explicit_block')
        self.assertEqual(plan['reason'], 'retry_limit_exhausted')

        zero_limit = controller.choose_host_recovery(
            {'run_id': 'r4b', 'idempotent': True},
            failure_kind='crash',
            attempts=1,
            retry_limit=0,
            host_available=True,
            fenced=True,
        )
        self.assertEqual(zero_limit['strategy'], 'explicit_block')
        self.assertEqual(zero_limit['reason'], 'retry_limit_exhausted')

    def test_idempotent_fenced_retry(self):
        plan = controller.choose_host_recovery(
            {'run_id': 'r5', 'idempotent': True},
            failure_kind='crash',
            attempts=0,
            retry_limit=2,
            checkpoint_verified=False,
            host_available=True,
            fenced=True,
        )
        self.assertEqual(plan['strategy'], 'safe_retry')
        self.assertEqual(plan['reason'], 'idempotent_fenced_retry')


if __name__ == '__main__':
    unittest.main()
