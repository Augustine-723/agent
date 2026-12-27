"""Deterministic tests for quota_scheduler.py and autonomous_dev_loop.py admission & ledger invariants."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomous_dev_loop as adl
import quota_scheduler as qs


def _make_quota(
    *,
    now_s=1_700_000_000.0,
    obs_at=None,
    codex_5h=57.0,
    codex_5h_h=4.0,
    codex_wk=48.0,
    codex_wk_h=140.0,
    gem_5h=84.0,
    gem_5h_h=3.0,
    gem_wk=58.0,
    gem_wk_h=18.0,
    include_codex_wk=True,
):
    c_rows = [
        {"group": "codex", "window": "5 h", "unit": "%", "left": codex_5h, "exhausted": codex_5h <= 0, "reset": (now_s + codex_5h_h * 3600) * 1000},
    ]
    if include_codex_wk:
        c_rows.append(
            {"group": "codex", "window": "168 h", "unit": "%", "left": codex_wk, "exhausted": codex_wk <= 0, "reset": (now_s + codex_wk_h * 3600) * 1000}
        )
    return {
        "at": now_s if obs_at is None else obs_at,
        "available": {"o": codex_5h > 0 and codex_wk > 0, "g": gem_5h > 0 and gem_wk > 0},
        "snapshot": {
            "at": now_s if obs_at is None else obs_at,
            "o": {"rows": c_rows},
            "g": {
                "rows": [
                    {"group": "Gemini Models", "bucket": "gemini-weekly", "window": "weekly", "unit": "%", "left": gem_wk, "exhausted": gem_wk <= 0, "reset": (now_s + gem_wk_h * 3600) * 1000},
                    {"group": "Gemini Models", "bucket": "gemini-5h", "window": "5h", "unit": "%", "left": gem_5h, "exhausted": gem_5h <= 0, "reset": (now_s + gem_5h_h * 3600) * 1000},
                    {"group": "Claude and GPT models", "bucket": "3p-weekly", "window": "weekly", "unit": "%", "left": 100.0, "exhausted": False, "reset": None},
                ]
            },
        },
    }


class TestQuotaScheduler(unittest.TestCase):
    def test_parse_live_schema_and_pre_reset_surplus_acceleration(self):
        now = 1_700_000_000.0
        q = _make_quota(now_s=now, gem_wk=58.0, gem_wk_h=18.0, gem_5h=84.0, codex_5h=57.0, codex_wk=48.0)
        objs = [
            {"id": "res-1", "status": "pending", "category": "research", "expected_value": 8.0, "uncertainty": 7.0, "risk": 3.0},
        ]
        dec = qs.recommend_schedule(q, objs, now_ts=now)
        self.assertEqual(dec["action"], "accelerate")
        self.assertEqual(dec["selected_provider"], "agy")
        self.assertEqual(dec["selected_objective_id"], "res-1")
        self.assertEqual(dec["organization_hint"], "swarm")
        self.assertLessEqual(dec["recommended_interval_s"], 300)
        self.assertTrue(dec["pre_reset_surplus"])

    def test_missing_window_and_stale_observation_fail_closed(self):
        now = 1_700_000_000.0
        objs = [{"id": "rel-1", "status": "pending", "category": "reliability"}]

        # Missing weekly window for codex -> codex NOT eligible
        q_miss = _make_quota(now_s=now, codex_5h=57.0, include_codex_wk=False, gem_5h=0.0, gem_wk=0.0)
        parsed = qs.parse_quota_snapshot(q_miss, now_ts=now)
        self.assertFalse(parsed["codex"]["known"])
        self.assertEqual(parsed["codex"]["status"], "unknown_missing_window")
        dec_miss = qs.recommend_schedule(q_miss, objs, now_ts=now)
        self.assertNotIn("codex", dec_miss["eligible_providers"])
        self.assertEqual(dec_miss["action"], "defer_quota")

        # 24h old snapshot with elapsed resets -> defer_quota_unknown (never accelerate!)
        q_stale = _make_quota(now_s=now - 86_400, codex_5h=80.0, codex_5h_h=5.0, gem_5h=80.0, gem_5h_h=5.0)
        dec_stale = qs.recommend_schedule(q_stale, objs, now_ts=now)
        self.assertEqual(dec_stale["action"], "defer_quota_unknown")
        self.assertEqual(dec_stale["eligible_providers"], [])
        self.assertFalse(dec_stale["quota_known"])

    def test_no_quota_consumption_when_no_pending_work(self):
        now = 1_700_000_000.0
        q = _make_quota(now_s=now, gem_wk=90.0, gem_wk_h=2.0, gem_5h=95.0)
        # Default (allow_replan_accel=False) keeps full 3600s dormant interval
        dec = qs.recommend_schedule(q, [], now_ts=now)
        self.assertEqual(dec["action"], "dormant")
        self.assertEqual(dec["idle_reason"], "no_pending_work")
        self.assertEqual(dec["recommended_interval_s"], 3600)

        # Surplus + owner idle + replanning eligible -> 900s (15 min)
        dec_acc = qs.recommend_schedule(q, [], now_ts=now, owner_active=False, allow_replan_accel=True)
        self.assertEqual(dec_acc["action"], "dormant")
        self.assertEqual(dec_acc["idle_reason"], "no_pending_work_surplus_replan")
        self.assertEqual(dec_acc["recommended_interval_s"], 900)

        # Owner active OR no surplus -> stays 3600s
        dec_own = qs.recommend_schedule(q, [], now_ts=now, owner_active=True, allow_replan_accel=True)
        self.assertEqual(dec_own["recommended_interval_s"], 3600)
        q_nosurp = _make_quota(now_s=now, gem_wk=40.0, gem_wk_h=120.0, gem_5h=50.0, codex_wk=40.0, codex_wk_h=120.0)
        dec_ns = qs.recommend_schedule(q_nosurp, [], now_ts=now, owner_active=False, allow_replan_accel=True)
        self.assertEqual(dec_ns["recommended_interval_s"], 3600)

    def test_can_accelerate_empty_replan_respects_fp_cooldown_and_budget(self):
        import datetime as _dt
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            today = _dt.date.today().isoformat()
            bl = {"objectives": []}
            base_state = {"paused": False, "last_head": None, "replans": []}
            self.assertTrue(adl._can_accelerate_empty_replan(root, bl, base_state, enable_replan=True, max_replans_per_day=8))
            fp = adl._context_fingerprint(root, bl, base_state)
            self.assertFalse(adl._can_accelerate_empty_replan(root, bl, {**base_state, "last_no_work_fp": fp}, enable_replan=True, max_replans_per_day=8))
            self.assertFalse(adl._can_accelerate_empty_replan(root, bl, {**base_state, "replans": [{"day": today, "fp": fp, "outcome": "rejected:x"}, {"day": today, "fp": fp, "outcome": "rejected:y"}]}, enable_replan=True, max_replans_per_day=8))
            self.assertFalse(adl._can_accelerate_empty_replan(root, bl, {**base_state, "replans": [{"day": today, "fp": "other"}] * 8}, enable_replan=True, max_replans_per_day=8))

    def test_emergency_reserve_cost_margin_and_owner_reserved_capacity(self):
        now = 1_700_000_000.0
        objs_cost10 = [{"id": "exp-1", "status": "pending", "category": "experiment", "cost": 10.0}]

        # 16% left with 15% reserve -> only 1% usable < cost 10% -> defer_quota!
        q_thin = _make_quota(now_s=now, codex_5h=16.0, codex_wk=16.0, gem_5h=0.0, gem_wk=0.0)
        dec_thin = qs.recommend_schedule(q_thin, objs_cost10, now_ts=now)
        self.assertEqual(dec_thin["action"], "defer_quota")
        self.assertEqual(dec_thin["eligible_providers"], [])

        # Between 15% and 30% -> allowed when owner idle, deferred when owner_active=True
        objs = [{"id": "exp-2", "status": "pending", "category": "experiment", "cost": 2.0}]
        q_mid = _make_quota(now_s=now, codex_5h=25.0, codex_wk=50.0, gem_5h=24.0, gem_wk=50.0)
        self.assertEqual(qs.recommend_schedule(q_mid, objs, now_ts=now, owner_active=False)["action"], "run")
        dec_owner = qs.recommend_schedule(q_mid, objs, now_ts=now, owner_active=True)
        self.assertEqual(dec_owner["action"], "defer_owner")
        self.assertEqual(dec_owner["idle_reason"], "owner_reserved_capacity")

    def test_ledger_tracks_per_window_deltas_pre_reset_and_verified_flag(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "quota_ledger.json"
            now = 1_700_000_000.0
            objs = [{"id": "rel-1", "status": "pending", "category": "reliability"}]

            q1 = _make_quota(now_s=now, gem_wk=60.0, gem_wk_h=2.0, gem_5h=80.0, codex_5h=50.0, codex_wk=50.0)
            d1 = qs.recommend_schedule(q1, objs, now_ts=now)
            # Plain COMPLETED without objective_verified must NOT increment verified_outcomes!
            qs.update_ledger(lp, d1, session_duration_s=30.0, outcome="COMPLETED", objective_verified=False, now_ts=now)

            # Same reset window: short 80->72 (delta 8.0), weekly 60->54.5 (delta 5.5) — NEVER summed!
            q2 = _make_quota(
                now_s=now + 600,
                gem_wk=54.5,
                gem_wk_h=2.0 - 600 / 3600,
                gem_5h=72.0,
                gem_5h_h=3.0 - 600 / 3600,
                codex_5h=50.0,
                codex_5h_h=4.0 - 600 / 3600,
                codex_wk=50.0,
                codex_wk_h=140.0 - 600 / 3600,
            )
            d2 = qs.recommend_schedule(q2, objs, now_ts=now + 600)
            qs.update_ledger(lp, d2, session_duration_s=10.0, outcome="COMPLETED", objective_verified=True, now_ts=now + 600)

            # Weekly resets -> recorded as last_observed_before_reset with unused_at_reset_exact=None
            q3 = _make_quota(now_s=now + 8000, gem_wk=100.0, gem_wk_h=168.0, gem_5h=100.0)
            d3 = qs.recommend_schedule(q3, [], now_ts=now + 8000)
            led = qs.update_ledger(lp, d3, now_ts=now + 8000)

            agy_wins = led["providers"]["agy"]["windows"]
            self.assertNotIn("consumed_pct_total", led["providers"]["agy"])
            self.assertAlmostEqual(agy_wins["short"]["observed_provider_delta_pct"], 0.0, places=2)  # reset cleared
            self.assertEqual(agy_wins["weekly"]["attribution"], "provider_wide_not_autodev_only")
            pre = [u for u in led["last_observed_before_reset"] if u["provider"] == "agy" and u["window"] == "weekly"]
            self.assertEqual(len(pre), 1)
            self.assertEqual(pre[0]["last_observed_left_pct"], 54.5)
            self.assertIsNone(pre[0]["unused_at_reset_exact"])
            self.assertEqual(led["completed_sessions"], 2)
            self.assertEqual(led["verified_outcomes"], 1)
            self.assertEqual(led["total_sessions"], 2)
            self.assertEqual(led["idle_reasons"]["no_pending_work"], 1)

    def test_tick_enforces_authoritative_gate_for_all_audit_cases(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            now = 1_700_000_000.0
            calls = []

            def _runner(agent, prompt, repo_root, timeout_s=120):
                calls.append((agent, prompt))
                return 0, "plain unverified output", ""

            # Case 1: codex=0%, agy=80%, objective agent=codex -> MUST NOT call codex!
            b1 = root / "b1.json"
            b1.write_text(json.dumps({"objectives": [
                {"id": "rel-c", "status": "pending", "category": "reliability", "agent": "codex", "prompt": "fix"}
            ]}))
            r1 = adl.tick(
                repo_root=root, state_path=root / "s1.json", backlog_path=b1, lock_path=root / "l1.lock",
                receipts_dir=root / "r1", memory_db_path=root / "m1.sqlite", quota_ledger_path=root / "led1.json",
                agent_runner=_runner, notify_fn=lambda *a, **kw: {"ok": False}, check_git=False, enable_replan=False,
                available_providers=["agy", "codex"],
                quota_provider=_make_quota(now_s=now, codex_5h=0.0, gem_5h=80.0),
                now_ts=now,
            )
            self.assertTrue(all(a != "codex" for a, _ in calls), f"codex was called despite 0%: {calls}")
            self.assertEqual(r1["receipt"]["agent"], "agy")
            calls.clear()

            # Case 2: hard require_provider=True on codex=0% -> deferred, ZERO calls!
            b2 = root / "b2.json"
            b2.write_text(json.dumps({"objectives": [
                {"id": "rel-hard", "status": "pending", "category": "reliability", "agent": "codex", "require_provider": True, "prompt": "fix"}
            ]}))
            r2 = adl.tick(
                repo_root=root, state_path=root / "s2.json", backlog_path=b2, lock_path=root / "l2.lock",
                receipts_dir=root / "r2", memory_db_path=root / "m2.sqlite", quota_ledger_path=root / "led2.json",
                agent_runner=_runner, notify_fn=lambda *a, **kw: {"ok": False}, check_git=False, enable_replan=False,
                available_providers=["agy", "codex"],
                quota_provider=_make_quota(now_s=now, codex_5h=0.0, gem_5h=80.0),
                now_ts=now,
            )
            self.assertEqual(r2["status"], "deferred_quota")
            self.assertEqual(len(calls), 0)

            # Case 3: both 0%, empty queue, enable_replan=True -> ZERO replanner calls!
            b3 = root / "b3.json"
            b3.write_text(json.dumps({"objectives": []}))
            r3 = adl.tick(
                repo_root=root, state_path=root / "s3.json", backlog_path=b3, lock_path=root / "l3.lock",
                receipts_dir=root / "r3", memory_db_path=root / "m3.sqlite", quota_ledger_path=root / "led3.json",
                agent_runner=_runner, notify_fn=lambda *a, **kw: {"ok": False}, check_git=False, enable_replan=True,
                available_providers=["agy", "codex"],
                quota_provider=_make_quota(now_s=now, codex_5h=0.0, gem_5h=0.0),
                now_ts=now,
            )
            self.assertEqual(r3["status"], "deferred_quota")
            self.assertFalse(r3["llm_invoked"])
            self.assertEqual(len(calls), 0)

            # Case 4: codex=16%, agy=0%, cost=10 -> deferred, ZERO calls!
            b4 = root / "b4.json"
            b4.write_text(json.dumps({"objectives": [
                {"id": "exp-big", "status": "pending", "category": "experiment", "cost": 10, "prompt": "big"}
            ]}))
            r4 = adl.tick(
                repo_root=root, state_path=root / "s4.json", backlog_path=b4, lock_path=root / "l4.lock",
                receipts_dir=root / "r4", memory_db_path=root / "m4.sqlite", quota_ledger_path=root / "led4.json",
                agent_runner=_runner, notify_fn=lambda *a, **kw: {"ok": False}, check_git=False, enable_replan=False,
                available_providers=["agy", "codex"],
                quota_provider=_make_quota(now_s=now, codex_5h=16.0, codex_wk=16.0, gem_5h=0.0),
                now_ts=now,
            )
            self.assertEqual(r4["status"], "deferred_quota")
            self.assertEqual(len(calls), 0)

            # Case 5: stale 24h observation -> deferred_quota_unknown, ZERO calls!
            b5 = root / "b5.json"
            b5.write_text(json.dumps({"objectives": [
                {"id": "rel-stale", "status": "pending", "category": "reliability", "prompt": "fix"}
            ]}))
            r5 = adl.tick(
                repo_root=root, state_path=root / "s5.json", backlog_path=b5, lock_path=root / "l5.lock",
                receipts_dir=root / "r5", memory_db_path=root / "m5.sqlite", quota_ledger_path=root / "led5.json",
                agent_runner=_runner, notify_fn=lambda *a, **kw: {"ok": False}, check_git=False, enable_replan=False,
                available_providers=["agy", "codex"],
                quota_provider=_make_quota(now_s=now - 86_400, codex_5h=80.0, gem_5h=80.0),
                now_ts=now,
            )
            self.assertEqual(r5["status"], "deferred_quota_unknown")
            self.assertEqual(len(calls), 0)

            # Case 6: explicit quota_provider returning None -> deferred_quota_unknown, ZERO calls!
            r6 = adl.tick(
                repo_root=root, state_path=root / "s6.json", backlog_path=b5, lock_path=root / "l6.lock",
                receipts_dir=root / "r6", memory_db_path=root / "m6.sqlite", quota_ledger_path=root / "led6.json",
                agent_runner=_runner, notify_fn=lambda *a, **kw: {"ok": False}, check_git=False, enable_replan=False,
                available_providers=["agy", "codex"],
                quota_provider=lambda: None,
                now_ts=now,
            )
            self.assertEqual(r6["status"], "deferred_quota_unknown")
            self.assertEqual(len(calls), 0)

    def test_should_run_now_dynamic_wake_and_tier1_bypass(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.json"
            now = 1_700_000_000.0
            q = _make_quota(now_s=now, codex_5h=50.0, gem_5h=80.0, gem_wk=60.0, gem_wk_h=12.0)
            dec = qs.recommend_schedule(q, [{"id": "res-1", "status": "pending", "category": "research"}], now_ts=now)
            qs.update_ledger(lp, dec, now_ts=now)

            # Paused -> never run
            ok, why = qs.should_run_now(lp, [], paused=True, now_ts=now + 500)
            self.assertFalse(ok)
            self.assertEqual(why, "paused")

            # Before next_tick_at (accelerated 300s) -> skip
            ok, why = qs.should_run_now(lp, [{"id": "res-1", "status": "pending", "category": "research"}], now_ts=now + 60)
            self.assertFalse(ok)
            self.assertTrue(why.startswith("waiting_next_tick:"))

            # After next_tick_at -> run
            ok, why = qs.should_run_now(lp, [{"id": "res-1", "status": "pending", "category": "research"}], now_ts=now + 310)
            self.assertTrue(ok)
            self.assertEqual(why, "interval_elapsed")

            # Tier-1 user task bypasses cooldown immediately
            ok, why = qs.should_run_now(lp, [{"id": "usr-1", "status": "pending", "category": "user_task"}], now_ts=now + 5)
            self.assertTrue(ok)
            self.assertEqual(why, "tier1_user_task_immediate")

    def test_detect_owner_active_readonly_dispatch17_and_leases(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db_p = root / "studio.sqlite"
            leases_d = root / "cli-leases"
            leases_d.mkdir()
            now = 1_700_000_000.0

            # Absent DB/empty leases -> unknown and protected
            act, _ = qs.detect_owner_active(studio_db_path=root / "missing.sqlite", cli_leases_dir=leases_d, now_ts=now)
            self.assertTrue(act)

            # Running dispatch17 task -> active
            con = sqlite3.connect(str(db_p))
            con.execute("CREATE TABLE dispatch17 (task_id TEXT, state TEXT)")
            con.execute("INSERT INTO dispatch17 VALUES ('t1', 'RUNNING')")
            con.commit()
            con.close()
            act, reason = qs.detect_owner_active(studio_db_path=db_p, cli_leases_dir=leases_d, now_ts=now)
            self.assertTrue(act)
            self.assertEqual(reason, "dispatch17_active:1")

            # Cleared DB + real flock, even if old mtime -> active
            con = sqlite3.connect(str(db_p))
            con.execute("DELETE FROM dispatch17")
            con.commit()
            con.close()
            import os
            lease = leases_d / "owner-session.lock"
            lease.write_text("pid=123", encoding="utf-8")
            os.utime(lease, (now - 10000, now - 10000))
            import fcntl
            with lease.open("rb") as locked:
                fcntl.flock(locked, fcntl.LOCK_EX | fcntl.LOCK_NB)
                act, reason = qs.detect_owner_active(studio_db_path=db_p, cli_leases_dir=leases_d, now_ts=now)
                self.assertTrue(act)
                self.assertTrue(reason.startswith("interactive_lease:"))
            self.assertEqual(qs.detect_owner_active(studio_db_path=db_p, cli_leases_dir=leases_d), (False, "owner_idle"))

    def test_adaptive_replan_cap_prompt_constraint_and_digest_summary(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lp = root / "ledger.json"
            now = 1_700_000_000.0
            surplus_dec = {
                "quota_known": True,
                "pre_reset_surplus": True,
                "owner_active": False,
                "eligible_providers": ["agy"],
                "providers": {},
            }
            self.assertEqual(qs.effective_max_replans_per_day(surplus_dec, base_cap=8, hard_ceiling=16), 16)
            self.assertEqual(qs.effective_max_replans_per_day({**surplus_dec, "owner_active": True}, base_cap=8, hard_ceiling=16), 8)
            self.assertEqual(qs.effective_max_replans_per_day({**surplus_dec, "pre_reset_surplus": False}, base_cap=8, hard_ceiling=16), 8)

            prompt = adl._build_replan_prompt(root, {"objectives": []}, root / "r")
            self.assertIn("40 and 1200 characters", prompt)

            q = _make_quota(now_s=now, codex_5h=50.0, gem_5h=80.0, gem_wk=60.0, gem_wk_h=12.0)
            dec = qs.recommend_schedule(q, [{"id": "rel-1", "status": "pending", "category": "reliability"}], now_ts=now)
            qs.update_ledger(lp, dec, session_duration_s=12.5, outcome="COMPLETED", objective_verified=False, now_ts=now)
            txt = qs.format_quota_summary(lp, zh=True)
            self.assertIn("provider 整體", txt)
            self.assertIn("12.5s", txt)
            self.assertIn("完成回合：1｜客觀驗證：0", txt)

            # Verify activity_report.py renders the quota ledger section end-to-end
            import activity_report as ar
            (root / "autodev_quota_ledger.json").write_text(lp.read_text(encoding="utf-8"), encoding="utf-8")
            rep_data = ar.collect_activity(
                window="24h",
                now=now,
                state_dir=root,
                repos=(),
                research_issues_path=None,
                include_live_host=False,
            )
            self.assertIsNotNone(rep_data.get("quota_ledger_path"))
            rep_txt = ar.format_report(rep_data, zh=True)
            self.assertIn("配額與自主排程", rep_txt)
            self.assertIn("完成回合：1｜客觀驗證：0", rep_txt)

    def test_wake_cli_subprocess_respects_dynamic_cooldown_and_pause(self):
        import subprocess
        import time
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            state_dir = fake_home / ".duo-research"
            state_dir.mkdir(parents=True)
            now = time.time()
            # Pre-seed ledger with next_tick_at 600s in the future -> --wake MUST skip with 0 LLM calls
            ledger = {
                "providers": {},
                "last_observed_before_reset": [],
                "productive_seconds": 0.0,
                "idle_reasons": {},
                "idle_seconds_by_reason": {},
                "completed_sessions": 0,
                "verified_outcomes": 0,
                "total_sessions": 0,
                "last_decision": {"next_tick_at": now + 600.0, "action": "run"},
                "updated_at": now,
            }
            (state_dir / "autodev_quota_ledger.json").write_text(json.dumps(ledger), encoding="utf-8")
            (state_dir / "autodev_state.json").write_text(json.dumps({"paused": False, "sessions": [], "replans": []}), encoding="utf-8")
            (state_dir / "autodev_backlog.json").write_text(json.dumps({"objectives": [{"id": "res-w", "status": "pending", "category": "research"}]}), encoding="utf-8")

            env = {"PATH": "/usr/bin:/bin", "HOME": str(fake_home), "DUO_DISABLE_DISCORD_NOTIFY": "1"}
            p_skip = subprocess.run(
                [sys.executable, str(Path(__file__).resolve().parent / "autonomous_dev_loop.py"), "--wake"],
                env=env, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(p_skip.returncode, 0, p_skip.stderr)
            out_skip = json.loads(p_skip.stdout)
            self.assertEqual(out_skip["status"], "skipped_wake")
            self.assertFalse(out_skip["llm_invoked"])
            self.assertTrue(out_skip["reason"].startswith("waiting_next_tick:"))

            # Pause flag -> --wake MUST skip with reason=paused
            (state_dir / "autodev_state.json").write_text(json.dumps({"paused": True, "sessions": [], "replans": []}), encoding="utf-8")
            p_pause = subprocess.run(
                [sys.executable, str(Path(__file__).resolve().parent / "autonomous_dev_loop.py"), "--wake"],
                env=env, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(p_pause.returncode, 0, p_pause.stderr)
            out_pause = json.loads(p_pause.stdout)
            self.assertEqual(out_pause["status"], "skipped_wake")
            self.assertEqual(out_pause["reason"], "paused")


if __name__ == "__main__":
    unittest.main()
