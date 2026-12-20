"""Comprehensive test suite for DuoAI Research Orchestrator (v16)."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import orchestrator16
import personal130
import scheduler15
import studio


class Orchestrator16Tests(unittest.TestCase):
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
            orchestrator16.init(c)

    def tearDown(self):
        studio.ROOT = self.orig_root
        self.tmp.cleanup()

    def test_fault_classification_matrix(self):
        ok_snap = {
            'disk': {'used_pct': 40.0, 'free_gb': 120.0},
            'ram': {'used_pct': 45.0},
            'gpu': {'available': True, 'devices': [{'name': 'RTX 4060'}]},
            'tmux_sessions': ['train1'],
            'python_procs': [{'cmd': 'python train.py'}],
            'logs': [{'name': 'train.log', 'idle_s': 20.0, 'error': ''}],
        }
        self.assertEqual(orchestrator16.classify_host_fault(ok_snap, {'expected_tmux': ['train1']})[0], 'ok')
        self.assertEqual(orchestrator16.classify_host_fault(None, {}, 'ssh: connect timed out')[0], 'ssh_timeout')
        self.assertEqual(orchestrator16.classify_host_fault(None, {}, 'Permission denied (publickey)')[0], 'ssh_auth_failed')
        self.assertEqual(orchestrator16.classify_host_fault(None, {}, 'ssh: No route to host')[0], 'ssh_unreachable')

        low_disk = {**ok_snap, 'disk': {'used_pct': 97.0, 'free_gb': 5.0}}
        self.assertEqual(orchestrator16.classify_host_fault(low_disk)[0], 'disk_low')

        high_ram = {**ok_snap, 'ram': {'used_pct': 98.0}}
        self.assertEqual(orchestrator16.classify_host_fault(high_ram)[0], 'ram_high')

        no_gpu = {**ok_snap, 'gpu': {'available': False, 'error': 'missing'}}
        self.assertEqual(orchestrator16.classify_host_fault(no_gpu)[0], 'gpu_unavailable')

        oom = {**ok_snap, 'logs': [{'name': 't.log', 'idle_s': 10.0, 'error': 'CUDA out of memory'}]}
        self.assertEqual(orchestrator16.classify_host_fault(oom)[0], 'gpu_oom')

        err = {**ok_snap, 'logs': [{'name': 't.log', 'idle_s': 10.0, 'error': 'RuntimeError: nan loss'}]}
        self.assertEqual(orchestrator16.classify_host_fault(err)[0], 'training_error')

        miss = {**ok_snap, 'tmux_sessions': []}
        self.assertEqual(orchestrator16.classify_host_fault(miss, {'expected_tmux': ['train1']})[0], 'process_missing')

        stall = {**ok_snap, 'logs': [{'name': 't.log', 'idle_s': 1200.0, 'error': ''}]}
        self.assertEqual(orchestrator16.classify_host_fault(stall, {'stall_seconds': 900})[0], 'log_stalled')

        # Repro: stale completed logs with DONE status marker must NOT fault the host.
        done_stale = {
            **ok_snap,
            'logs': [
                {'name': 'e64_model3.log', 'idle_s': 40771.9, 'mtime': 1000.0, 'tail': 'Compatibility PASS', 'error': ''},
                {'name': 'e63_holdout_a.status', 'idle_s': 41069.0, 'mtime': 702.0, 'tail': 'DONE', 'error': ''},
            ],
        }
        self.assertEqual(orchestrator16.classify_host_fault(done_stale, {'stall_seconds': 1800})[0], 'ok')

        # Repro: non-training Duo/CLI utility procs must NOT trigger log_stalled.
        utility_only = {
            **ok_snap,
            'python_procs': [
                {'cmd': '/home/augustine/DuoAI-dev/.venv/bin/python /home/augustine/DuoAI-v19.2-rc/engine/Duo.py --no-browser'},
                {'cmd': '/home/augustine/.gemini/bin/agy --hub --hub-port=35673'},
                {'cmd': 'python /home/augustine/DuoAI-dev/engine/duoctl.py schedule-tick'},
            ],
            'logs': [{'name': 'e64_model3.log', 'idle_s': 40771.9, 'mtime': 1000.0, 'tail': 'Compatibility PASS', 'error': ''}],
        }
        self.assertEqual(orchestrator16.classify_host_fault(utility_only, {'stall_seconds': 1800})[0], 'ok')

        # Connectivity stays distinct from watchdog health faults.
        self.assertEqual(orchestrator16._host_connectivity({'status': 'degraded', 'fault_class': 'log_stalled', 'snapshot': ok_snap}), 'online')
        self.assertEqual(orchestrator16._host_connectivity({'status': 'fault', 'fault_class': 'ssh_timeout', 'snapshot': None}), 'offline')

    def test_watchdog_finite_retry_and_recovery_notice(self):
        orchestrator16.upsert_host('host-b', 'Host B', transport='ssh', ssh_alias='worker-b', config={'max_retries': 2})
        t0 = 1800000000.0
        with patch('orchestrator16.probe_host', return_value=(None, 5000.0, 'ssh: connect timed out')):
            r1 = orchestrator16.watchdog_tick(now=t0, sync_results=False)
            self.assertEqual(r1['healthy_hosts'], 0)
            self.assertEqual(orchestrator16.get_host('host-b')['status'], 'degraded')
            r2 = orchestrator16.watchdog_tick(now=t0 + 60, sync_results=False)
            self.assertEqual(orchestrator16.get_host('host-b')['status'], 'fault')
            self.assertEqual(orchestrator16.get_host('host-b')['consecutive_failures'], 2)
        ok_snap = {
            'disk': {'used_pct': 20.0, 'free_gb': 200.0},
            'ram': {'used_pct': 30.0},
            'gpu': {'available': True, 'devices': [{'name': 'RTX 4060'}]},
            'tmux_sessions': [], 'python_procs': [], 'logs': [],
        }
        with patch('orchestrator16.probe_host', return_value=(ok_snap, 18.0, None)):
            r3 = orchestrator16.watchdog_tick(now=t0 + 120, sync_results=False)
            self.assertEqual(r3['healthy_hosts'], 1)
            self.assertEqual(orchestrator16.get_host('host-b')['status'], 'online')
            self.assertEqual(orchestrator16.get_host('host-b')['consecutive_failures'], 0)
        events = orchestrator16.list_events()
        self.assertTrue(any(e['kind'] == 'watchdog_fault' for e in events))
        self.assertTrue(any(e['kind'] == 'watchdog_recovered' for e in events))

    def test_persistent_queue_dependencies_dedup_and_single_owner_locks(self):
        orchestrator16.upsert_project('p1', 'Project 1', 'Reach 0.8', mode='managed', owner='duo')
        t1 = orchestrator16.enqueue_task('p1', 'Base run', task_id='t1', priority=80,
                                         resource_lock='gpu:a', external_ref='exp-001')
        t1_dup = orchestrator16.enqueue_task('p1', 'Duplicate base', task_id='t1-dup', external_ref='exp-001')
        self.assertEqual(t1['id'], t1_dup['id'])
        self.assertEqual(t1['status'], 'ready')

        t2 = orchestrator16.enqueue_task('p1', 'Followup run', task_id='t2', priority=90,
                                         depends_on=['t1'], resource_lock='gpu:a')
        self.assertEqual(t2['status'], 'pending')

        # External lock blocks Duo dispatch on project.
        orchestrator16.acquire_lock('project:p1', 'antigravity', 'agy-session-1')
        blocked = orchestrator16.dispatch_next('p1')
        self.assertEqual(blocked['status'], 'blocked')
        self.assertEqual(blocked['reason'], 'locked_by_antigravity')
        with self.assertRaises(ValueError):
            orchestrator16.release_lock('project:p1', owner_kind='duo')
        orchestrator16.release_lock('project:p1', owner_kind='antigravity', owner_id='agy-session-1')

        # Dispatch t1 (t2 is still pending on t1).
        d1 = orchestrator16.dispatch_next('p1')
        self.assertEqual(d1['status'], 'dispatched')
        self.assertEqual(d1['task_id'], 't1')

        # Complete t1 -> automatically unlocks t2 and updates best_result.
        done = orchestrator16.complete_task('t1', {'success_rate': 0.62}, checkpoint_path='out/best.keras')
        self.assertIn('t2', done['promoted'])
        self.assertAlmostEqual(orchestrator16.get_project('p1')['best_result']['value'], 0.62)

        d2 = orchestrator16.dispatch_next('p1')
        self.assertEqual(d2['task_id'], 't2')

    def test_read_only_mode_refuses_dispatch_and_scheduler_recovery(self):
        orchestrator16.upsert_project('ro', 'ReadOnly Proj', 'Observe only', mode='read_only', owner='antigravity')
        orchestrator16.enqueue_task('ro', 'No dispatch', task_id='ro1')
        self.assertEqual(orchestrator16.dispatch_next('ro')['reason'], 'read_only_mode')

        orchestrator16.upsert_project('mg', 'Managed Proj', 'Auto recover', mode='managed', owner='duo')
        orchestrator16.upsert_host('ha', 'Host A', transport='local')
        orchestrator16.enqueue_task('mg', 'Recoverable', task_id='r1', host_id='ha', resource_lock='gpu:ha', max_retries=1)
        t0 = 1800000000.0
        orchestrator16.dispatch_next('mg', now=t0)
        rec1 = orchestrator16.recover_stale_tasks('mg', stale_seconds=600, now=t0 + 700)
        self.assertEqual(rec1['recovered'], ['r1'])
        self.assertEqual(orchestrator16.get_task('r1')['status'], 'ready')
        self.assertEqual(orchestrator16.get_task('r1')['retry_count'], 1)
        # Dispatch again and exceed max_retries -> blocked
        orchestrator16.dispatch_next('mg', now=t0 + 710)
        rec2 = orchestrator16.recover_stale_tasks('mg', stale_seconds=600, now=t0 + 1400)
        self.assertEqual(rec2['blocked'], ['r1'])
        self.assertEqual(orchestrator16.get_task('r1')['status'], 'blocked')

    def test_adaptive_routing_quota_exhausted_and_manual_disable(self):
        healthy_snap = {
            'at': time.time(),
            'o': {'rows': [{'limitId': 'codex', 'group': 'codex', 'window': '5 h', 'left': 60.0, 'exhausted': False}]},
            'g': {'rows': [
                {'group': 'Gemini Models', 'bucket': 'gemini-5h', 'window': '5h', 'left': 70.0, 'exhausted': False},
                {'group': 'Claude and GPT models', 'bucket': '3p-5h', 'window': '5h', 'left': 80.0, 'exhausted': False},
            ]},
        }
        with patch('usage.snapshot', return_value=healthy_snap):
            r_simple = orchestrator16.adaptive_route('simple')
            self.assertEqual(r_simple['strategy'], 'single')
            self.assertEqual(len(r_simple['participants']), 1)

            r_complex = orchestrator16.adaptive_route('complex')
            self.assertEqual(r_complex['strategy'], 'primary_review')
            self.assertEqual(len(r_complex['participants']), 2)

            r_crit = orchestrator16.adaptive_route('critical')
            self.assertEqual(r_crit['strategy'], 'multi_model_discussion')
            self.assertEqual(len(r_crit['participants']), 3)

            r_no_o = orchestrator16.adaptive_route('simple', manual_disable=['o'])
            self.assertNotEqual(r_no_o['primary'], 'o')

            with self.assertRaises(ValueError):
                orchestrator16.adaptive_route('simple', manual_provider='o', manual_disable=['o'])

        future_ms = int((time.time() + 3600) * 1000)
        exhausted_snap = {
            'at': time.time(),
            'o': {'rows': [{'limitId': 'codex', 'group': 'codex', 'window': '5 h', 'left': 0.0, 'exhausted': True, 'reset': future_ms}]},
            'g': {'rows': [
                {'group': 'Gemini Models', 'bucket': 'gemini-5h', 'window': '5h', 'left': 0.0, 'exhausted': True, 'reset': future_ms},
                {'group': 'Claude and GPT models', 'bucket': '3p-5h', 'window': '5h', 'left': 0.0, 'exhausted': True, 'reset': future_ms},
            ]},
        }
        with patch('usage.snapshot', return_value=exhausted_snap):
            r_ex = orchestrator16.adaptive_route('critical')
            self.assertEqual(r_ex['strategy'], 'local_only')
            self.assertTrue(r_ex['quota_all_exhausted'])
            self.assertTrue(r_ex['allow_local_compute'])

    def test_cross_project_isolation_and_research_loop_guardrails(self):
        orchestrator16.upsert_project('alpha', 'Alpha', 'Goal A', mode='managed', owner='duo', config={'max_complexity_level': 2})
        orchestrator16.upsert_project('beta', 'Beta', 'Goal B', mode='managed', owner='duo')
        ta = orchestrator16.enqueue_task('alpha', 'Task A', task_id='ta1')
        orchestrator16.enqueue_task('beta', 'Task B', task_id='tb1')

        with self.assertRaises(ValueError):
            orchestrator16.assert_project_isolation('beta', ta['id'])
        ws_a = orchestrator16.project_workspace('alpha')
        self.assertEqual([t['id'] for t in ws_a['isolated']['backlog']], ['ta1'])

        hyp = orchestrator16.register_hypothesis('alpha', 'Test stop-line reward shaping', complexity_level=1, linked_task_id='ta1')
        with self.assertRaises(ValueError):
            orchestrator16.register_hypothesis('alpha', 'test stop-line reward shaping!', complexity_level=1)
        with self.assertRaises(ValueError):
            orchestrator16.register_hypothesis('alpha', 'Overly complex idea', complexity_level=3)
        with self.assertRaises(ValueError):
            orchestrator16.advance_hypothesis(hyp['id'], 'execute')
        h1 = orchestrator16.advance_hypothesis(hyp['id'], 'design')
        h2 = orchestrator16.advance_hypothesis(h1['id'], 'execute')
        h3 = orchestrator16.advance_hypothesis(h2['id'], 'evaluate')
        with self.assertRaises(ValueError):
            orchestrator16.advance_hypothesis(h3['id'], 'review')
        h4 = orchestrator16.advance_hypothesis(h3['id'], 'review', evidence_summary='dev100: 63% -> 68%')
        h5 = orchestrator16.advance_hypothesis(h4['id'], 'decision', decision='Promote to next validation')
        self.assertEqual(h5['status'], 'decided')

    def test_evaluator_verdicts_and_scheduler15_integration(self):
        orchestrator16.upsert_project(
            'ev', 'Eval Proj', 'Target 0.75', target_value=0.75, mode='read_only',
            config={'stagnation_runs': 3, 'min_delta': 0.01, 'regression_delta': 0.05},
        )
        t0 = 1800000000.0
        for idx, sr in enumerate((0.60, 0.65, 0.58)):
            t = orchestrator16.enqueue_task('ev', f'Run {idx}', task_id=f'ev-{idx}')
            orchestrator16.complete_task(t['id'], {'success_rate': sr}, auto_evaluate=False, now=t0 + idx * 10)
        ev_reg = orchestrator16.evaluate_project('ev', now=t0 + 40)
        self.assertEqual(ev_reg['verdict'], 'regression')
        self.assertIsNotNone(ev_reg['decision_id'])

        t_best = orchestrator16.enqueue_task('ev', 'Run Best', task_id='ev-best')
        orchestrator16.complete_task(t_best['id'], {'success_rate': 0.78}, auto_evaluate=False, now=t0 + 50)
        ev_ok = orchestrator16.evaluate_project('ev', now=t0 + 60)
        self.assertEqual(ev_ok['verdict'], 'target_reached')

        # Scheduler15 research_watchdog kind runs with zero LLM.
        scheduler15.upsert('research-watchdog', 'research_watchdog', 'ev', interval_s=60, config={'dispatch': False})
        with patch('orchestrator16.watchdog_tick', return_value={'changed': False, 'summary': '主機健康 2/2', 'hosts': [], 'healthy_hosts': 2}):
            run = scheduler15.run_one('research-watchdog', now=t0)
            self.assertEqual(run['status'], 'ok')
            self.assertIn('主機健康 2/2', run['summary'])

    def test_adapter_probe_honest_gui_policy(self):
        adapters = orchestrator16.probe_adapters(force=True)
        self.assertIn('adapters', adapters)
        self.assertTrue(adapters['gui_control_policy'])
        for a in adapters['adapters']:
            self.assertFalse(a['gui_direct_control'])

    def test_metric_filter_enforces_apples_to_apples_eval(self):
        orchestrator16.upsert_project(
            'mf', 'Split Guard', 'dev100 target 0.75', target_value=0.75, mode='read_only',
            config={'metric_filter': {'episodes': 100, 'seed_base': 500000}},
        )
        t30 = orchestrator16.enqueue_task('mf', 'Small 30-ep split', task_id='mf-30')
        orchestrator16.complete_task(t30['id'], {'episodes': 30, 'seed_base': 200000, 'success_rate': 0.90}, auto_evaluate=False)
        t100 = orchestrator16.enqueue_task('mf', 'Dev100 split', task_id='mf-100')
        orchestrator16.complete_task(t100['id'], {'episodes': 100, 'seed_base': 500000, 'success_rate': 0.63}, auto_evaluate=False)
        proj = orchestrator16.get_project('mf')
        self.assertAlmostEqual(proj['best_result']['value'], 0.63)
        ev = orchestrator16.evaluate_project('mf')
        self.assertEqual(ev['runs_count'], 1)
        self.assertEqual(ev['verdict'], 'tracking')

    def test_workspace_inspect_readonly_and_secret_filtering(self):
        pdir = self.root / 'proj'
        pdir.mkdir()
        (pdir / 'README.md').write_text('# Hello', encoding='utf-8')
        (pdir / 'secret.txt').write_text('should never leak', encoding='utf-8')
        (pdir / 'sub').mkdir()
        (pdir / 'sub' / 'app.py').write_text('print(1)\n', encoding='utf-8')
        orchestrator16.upsert_project('ws', 'WS Proj', 'Readonly inspect', mode='read_only',
                                      config={'project_dir': str(pdir)})
        files = orchestrator16.inspect_project_workspace('ws', 'files')
        names = [e['path'] for e in files['entries']]
        self.assertIn('README.md', names)
        self.assertIn('sub/app.py', names)
        self.assertNotIn('secret.txt', names)

        prev = orchestrator16.inspect_project_workspace('ws', 'preview', rel_path='README.md')
        self.assertEqual(prev['content'], '# Hello')
        with self.assertRaises(ValueError):
            orchestrator16.inspect_project_workspace('ws', 'preview', rel_path='secret.txt')
        with self.assertRaises(ValueError):
            orchestrator16.inspect_project_workspace('ws', 'preview', rel_path='../escape.txt')

        term = orchestrator16.inspect_project_workspace('ws', 'terminal')
        self.assertFalse(term['interactive_shell_enabled'])

        git_info = orchestrator16.inspect_project_workspace('ws', 'git')
        self.assertFalse(git_info['is_repo'])

    def test_evolution_status_honest_lifecycle(self):
        ev = orchestrator16.evolution_status()
        self.assertEqual(ev['repository'], 'Augustine-723/agent')
        self.assertEqual(ev['lifecycle'], ['Observe', 'Diagnose', 'Improve', 'Validate', 'Promote'])
        self.assertTrue(ev['policies']['user_tasks_priority'])
        self.assertTrue(ev['policies']['pause_on_quota_exhausted'])
        self.assertFalse(ev['policies']['autonomous_daemon'])

    def test_host_b_wsl_standby_diagnosis_and_backoff_skip(self):
        orchestrator16.upsert_host('host-b', 'Host B', role='worker', transport='ssh',
                                   ssh_alias='rtx4060-worker', config={'max_retries': 2})
        t0 = 1800000000.0
        offline_peer = {'hostname': 'rtx4060-worker', 'os': 'linux', 'online': False, 'active': False}
        online_peer = {'hostname': 'rtx4060-worker', 'os': 'linux', 'online': True, 'active': True}

        d_standby = orchestrator16.diagnose_host_incident(
            orchestrator16.get_host('host-b'), 'ssh_timeout', 'timed out',
            tailscale_fn=lambda _: offline_peer,
        )
        self.assertEqual(d_standby['code'], 'wsl_standby')
        self.assertEqual(d_standby['recommended_status'], 'standby')
        self.assertTrue(d_standby['retry_paused'])

        d_sshd = orchestrator16.diagnose_host_incident(
            orchestrator16.get_host('host-b'), 'ssh_timeout', 'timed out',
            tailscale_fn=lambda _: online_peer,
        )
        self.assertEqual(d_sshd['code'], 'ssh_service_unreachable')
        self.assertEqual(d_sshd['recommended_status'], 'fault')

        with patch('orchestrator16.probe_host', return_value=(None, 5000.0, 'ssh: connect timed out')) as mock_probe, \
             patch('orchestrator16._tailscale_peer_info', return_value=offline_peer):
            orchestrator16.watchdog_tick(now=t0, sync_results=False)
            orchestrator16.watchdog_tick(now=t0 + 60, sync_results=False)
            hb = orchestrator16.get_host('host-b')
            self.assertEqual(hb['status'], 'standby')
            self.assertEqual(hb['consecutive_failures'], 2)
            # Inside 300s standby window -> must NOT hammer SSH again
            r_skip = orchestrator16.watchdog_tick(now=t0 + 120, sync_results=False)
            self.assertTrue(r_skip['hosts'][0].get('skipped_backoff'))
            self.assertEqual(mock_probe.call_count, 2)

    def test_incident_to_agent_active_workload_dedup_and_quota_pause(self):
        t0 = 1800000000.0
        orchestrator16.upsert_project('wl', 'Workload', 'Run on B', mode='managed', owner='duo')
        orchestrator16.upsert_host('host-b', 'Host B', role='worker', transport='ssh',
                                   ssh_alias='rtx4060-worker', config={'max_retries': 1})
        t = orchestrator16.enqueue_task('wl', 'Active GPU job', task_id='job-b1', host_id='host-b', resource_lock='gpu:b')
        orchestrator16.dispatch_next('wl', now=t0)
        # Even though Tailscale says offline and tmux snapshot is empty, active job MUST block standby!
        offline_peer = {'hostname': 'rtx4060-worker', 'os': 'linux', 'online': False, 'active': False}
        healthy_q = {
            'at': t0,
            'o': {'rows': [{'limitId': 'codex', 'group': 'codex', 'window': '5 h', 'left': 80.0, 'exhausted': False}]},
            'g': {'rows': [
                {'group': 'Gemini Models', 'bucket': 'gemini-5h', 'window': '5h', 'left': 80.0, 'exhausted': False},
                {'group': 'Claude and GPT models', 'bucket': '3p-5h', 'window': '5h', 'left': 80.0, 'exhausted': False},
            ]},
        }
        with patch('orchestrator16.probe_host', return_value=(None, 5000.0, 'ssh: connect timed out')), \
             patch('orchestrator16._tailscale_peer_info', return_value=offline_peer), \
             patch('usage.snapshot', return_value=healthy_q):
            orchestrator16.watchdog_tick(now=t0 + 10, sync_results=False)
            hb = orchestrator16.get_host('host-b')
            self.assertEqual(hb['status'], 'fault')
            # Second tick must deduplicate -> still exactly 1 incident task!
            orchestrator16.watchdog_tick(now=t0 + 20, sync_results=False)
        inc_tasks = [x for x in orchestrator16.list_tasks('duo-incidents') if x['kind'] == 'incident_diagnosis']
        self.assertEqual(len(inc_tasks), 1)
        self.assertEqual(inc_tasks[0]['result_summary']['diagnosis']['expected_state'], 'active_workload')

        # Exhausted quota pauses AI diagnosis while keeping deterministic backoff active
        future_ms = int((t0 + 3600) * 1000)
        ex_q = {
            'at': t0,
            'o': {'rows': [{'limitId': 'codex', 'group': 'codex', 'window': '5 h', 'left': 0.0, 'exhausted': True, 'reset': future_ms}]},
            'g': {'rows': [
                {'group': 'Gemini Models', 'bucket': 'gemini-5h', 'window': '5h', 'left': 0.0, 'exhausted': True, 'reset': future_ms},
                {'group': 'Claude and GPT models', 'bucket': '3p-5h', 'window': '5h', 'left': 0.0, 'exhausted': True, 'reset': future_ms},
            ]},
        }
        with patch('usage.snapshot', return_value=ex_q):
            res_ex = orchestrator16.dispatch_incident_agent_task(
                {'id': 'host-c', 'role': 'worker'}, 'gpu_unavailable',
                {'code': 'gpu_unavailable', 'recommended_status': 'fault', 'summary': 'no gpu'}, now=t0 + 30,
            )
        self.assertFalse(res_ex['dispatched'])
        self.assertEqual(res_ex['reason'], 'quota_exhausted')


if __name__ == '__main__':
    unittest.main()
