"""Failure-first contracts for bounded autodev admission and ownership."""
import json
import tempfile
import unittest
import pathlib
import fcntl
import os
import time
from unittest.mock import patch

import autonomous_dev_loop as adl
import quota_scheduler as qs
from test_quota_scheduler import _make_quota

class CanaryAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.now = time.time()
        self.calls = []
        self.q = _make_quota(now_s=self.now)

    def tick(self, runner, *, replan=False, provider=None):
        p = self.root
        return adl.tick(repo_root=p, state_path=p/'state.json', backlog_path=p/'backlog.json',
                        lock_path=p/'tick.lock', receipts_dir=p/'receipts', memory_db_path=p/'memory.sqlite',
                        quota_ledger_path=p/'quota.json', check_git=False, enable_replan=replan,
                        available_providers=['agy','codex'], quota_provider=provider or (lambda: self.q),
                        owner_active=False, agent_runner=runner, now_ts=self.now,
                        cli_leases_dir=p/'cli-leases', notify_fn=lambda *a: None)

    def backlog(self, *objs):
        (self.root/'backlog.json').write_text(json.dumps({'objectives':list(objs)}))

    def objective(self, **kw):
        return {'id':'rel-control','status':'pending','agent':'agy','prompt':'Read-only validation', **kw}

    def test_same_rejected_fingerprint_suppressed_across_ticks(self):
        self.backlog()
        def runner(a,*args):
            self.calls.append(a)
            return 0, json.dumps({'has_work':True,'id':'auto-bad-prompt','prompt':'short'}), ''
        first=self.tick(runner,replan=True)
        self.assertTrue(first['status'].startswith('replan_rejected'))
        for _ in range(3):
            self.assertEqual(self.tick(runner,replan=True)['status'],'dormant_no_new_signal')
        self.assertEqual(len(self.calls),1)

    def test_review_rechecks_quota_after_primary(self):
        self.backlog(self.objective(risk='medium'))
        def runner(a,*args):
            self.calls.append(a)
            self.q = _make_quota(now_s=self.now, codex_5h=0)
            return 0,'unverified output',''
        r=self.tick(runner)
        self.assertEqual(self.calls,['agy'])
        self.assertEqual(r['status'],'completed_unreviewed')
        self.assertFalse(r['receipt']['quota_admissions'][-1]['admitted'])
        self.assertFalse(r['receipt']['objective_verified'])

    def test_failover_rechecks_quota_after_failed_primary(self):
        self.backlog(self.objective())
        def runner(a,*args):
            self.calls.append(a)
            self.q = _make_quota(now_s=self.now, codex_5h=0)
            return 1,'','failed'
        r=self.tick(runner)
        self.assertEqual(self.calls,['agy'])
        self.assertEqual(r['status'],'waiting_for_providers')
        self.assertEqual(json.loads((self.root/'backlog.json').read_text())['objectives'][0]['status'],'pending')

    def test_replanned_task_rechecks_cost(self):
        self.backlog()
        def runner(a,*args):
            self.calls.append(a)
            self.q = _make_quota(now_s=self.now,codex_5h=16,gem_5h=16)
            return 0,json.dumps({'has_work':True,'id':'auto-new-task','prompt':'Audit a real failure with a read-only check.'}),''
        r=self.tick(runner,replan=True)
        self.assertEqual(self.calls,['agy'])
        self.assertEqual(r['status'],'waiting_for_providers')
        self.assertEqual(json.loads((self.root/'backlog.json').read_text())['objectives'][0]['status'],'pending')

    def test_shared_lease_blocks_invocation(self):
        self.backlog(self.objective(require_provider=True))
        d=self.root/'cli-leases'; d.mkdir()
        with (d/'agy').open('a') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            r=self.tick(lambda *a: self.fail('must not invoke locked provider'))
        self.assertEqual(r['status'],'waiting_for_providers')
        self.assertFalse(r['llm_invoked'])

    def test_owner_unknown_protective_and_timeout_releases_process_group(self):
        self.assertEqual(qs.detect_owner_active(studio_db_path=self.root/'missing.sqlite',cli_leases_dir=self.root)[0],True)
        fake=self.root/'agy'
        fake.write_text('#!/bin/sh\nsleep 30 &\nwait\n')
        fake.chmod(0o755)
        t=time.monotonic()
        with patch.dict(os.environ,{'PATH':str(self.root)+':'+os.environ['PATH']}):
            rc,_,_=adl._run_agent('agy','controlled timeout',self.root,timeout_s=0.1)
        self.assertEqual(rc,124)
        self.assertLess(time.monotonic()-t,5)

    def test_explicit_provider_list_cannot_bypass_real_runner_quota(self):
        self.backlog(self.objective())
        p=self.root
        with patch.object(adl, "_default_quota_provider", return_value=None), patch.object(adl.shutil,"which",return_value="/fake/model"):
            r=adl.tick(repo_root=p,state_path=p/"state.json",backlog_path=p/"backlog.json",
                       lock_path=p/"tick.lock",receipts_dir=p/"receipts",memory_db_path=p/"memory.sqlite",
                       quota_ledger_path=p/"quota.json",check_git=False,enable_replan=False,
                       available_providers=["agy"],owner_active=False,cli_leases_dir=p/"cli-leases")
        self.assertEqual(r["status"],"deferred_quota_unknown")
        self.assertFalse(r["llm_invoked"])

    def test_missing_reset_not_spendable(self):
        q=_make_quota(now_s=self.now)
        q['snapshot']['o']['rows'][0]['reset']=None
        self.assertFalse(qs.parse_quota_snapshot(q,now_ts=self.now)['codex']['known'])

if __name__=='__main__':
    unittest.main()
