"""Deterministic tests for quota_scheduler.py and autonomous_dev_loop.py integration."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomous_dev_loop as adl
import quota_scheduler as qs


def _make_quota(
    *,
    now_s=1_700_000_000.0,
    codex_5h=57.0,
    codex_5h_h=4.0,
    codex_wk=48.0,
    codex_wk_h=140.0,
    gem_5h=84.0,
    gem_5h_h=3.0,
    gem_wk=58.0,
    gem_wk_h=18.0,
):
    return {
        "at": now_s,
        "available": {"o": codex_5h > 0 and codex_wk > 0, "g": gem_5h > 0 and gem_wk > 0},
        "snapshot": {
            "at": now_s,
            "o": {
                "rows": [
                    {"group": "codex", "window": "5 h", "left": codex_5h, "exhausted": codex_5h <= 0, "reset": (now_s + codex_5h_h * 3600) * 1000},
                    {"group": "codex", "window": "168 h", "left": codex_wk, "exhausted": codex_wk <= 0, "reset": (now_s + codex_wk_h * 3600) * 1000},
                ]
            },
            "g": {
                "rows": [
                    {"group": "Gemini Models", "bucket": "gemini-weekly", "window": "weekly", "left": gem_wk, "exhausted": gem_wk <= 0, "reset": (now_s + gem_wk_h * 3600) * 1000},
                    {"group": "Gemini Models", "bucket": "gemini-5h", "window": "5h", "left": gem_5h, "exhausted": gem_5h <= 0, "reset": (now_s + gem_5h_h * 3600) * 1000},
                    {"group": "Claude and GPT models", "bucket": "3p-weekly", "window": "weekly", "left": 100.0, "exhausted": False, "reset": None},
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

    def test_no_quota_consumption_when_no_pending_work(self):
        now = 1_700_000_000.0
        q = _make_quota(now_s=now, gem_wk=90.0, gem_wk_h=2.0, gem_5h=95.0)
        dec = qs.recommend_schedule(q, [], now_ts=now)
        self.assertEqual(dec["action"], "dormant")
        self.assertEqual(dec["idle_reason"], "no_pending_work")
        self.assertIsNone(dec["selected_provider"])

    def test_emergency_reserve_and_owner_reserved_capacity(self):
        now = 1_700_000_000.0
        objs = [{"id": "exp-1", "status": "pending", "category": "experiment", "expected_value": 5.0}]

        # Below 15% emergency reserve -> defer_quota
        q_low = _make_quota(now_s=now, codex_5h=12.0, codex_wk=40.0, gem_5h=14.0, gem_wk=50.0)
        dec_low = qs.recommend_schedule(q_low, objs, now_ts=now)
        self.assertEqual(dec_low["action"], "defer_quota")
        self.assertEqual(dec_low["idle_reason"], "all_providers_exhausted_or_reserved")
        self.assertIsNone(dec_low["selected_provider"])

        # Between 15% and 30% -> allowed when owner idle, deferred when owner_active=True
        q_mid = _make_quota(now_s=now, codex_5h=25.0, codex_wk=50.0, gem_5h=24.0, gem_wk=50.0)
        dec_idle = qs.recommend_schedule(q_mid, objs, now_ts=now, owner_active=False)
        self.assertEqual(dec_idle["action"], "run")
        dec_owner = qs.recommend_schedule(q_mid, objs, now_ts=now, owner_active=True)
        self.assertEqual(dec_owner["action"], "defer_owner")
        self.assertEqual(dec_owner["idle_reason"], "owner_reserved_capacity")

    def test_strict_priority_ranking_tiers(self):
        objs = [
            {"id": "exp-high", "status": "pending", "category": "experiment", "expected_value": 10.0},
            {"id": "res-1", "status": "pending", "category": "research", "expected_value": 7.0},
            {"id": "rel-1", "status": "pending", "category": "reliability", "expected_value": 6.0},
            {"id": "usr-1", "status": "pending", "category": "user_task", "expected_value": 4.0},
            {"id": "done-1", "status": "completed", "category": "user_task", "expected_value": 10.0},
        ]
        ranked = [o["id"] for o in qs.rank_objectives(objs)]
        self.assertEqual(ranked, ["usr-1", "rel-1", "res-1", "exp-high"])

    def test_ledger_tracks_consumption_unused_at_reset_and_verified_outcomes(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "quota_ledger.json"
            now = 1_700_000_000.0
            objs = [{"id": "rel-1", "status": "pending", "category": "reliability"}]

            q1 = _make_quota(now_s=now, gem_wk=60.0, gem_wk_h=2.0, gem_5h=80.0, codex_5h=50.0, codex_wk=50.0)
            d1 = qs.recommend_schedule(q1, objs, now_ts=now)
            qs.update_ledger(lp, d1, session_duration_s=30.0, outcome="COMPLETED", now_ts=now)

            # Same reset window, quota decreased by 5.5% weekly and 8.0% 5h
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
            qs.update_ledger(lp, d2, now_ts=now + 600)

            # Weekly window resets -> previous 54.5% recorded as unused_at_reset
            q3 = _make_quota(now_s=now + 8000, gem_wk=100.0, gem_wk_h=168.0, gem_5h=100.0)
            d3 = qs.recommend_schedule(q3, [], now_ts=now + 8000)
            led = qs.update_ledger(lp, d3, now_ts=now + 8000)

            self.assertAlmostEqual(led["providers"]["agy"]["consumed_pct_total"], 13.5, places=2)
            self.assertTrue(any(u["provider"] == "agy" and u["window"] == "weekly" and u["unused_pct"] == 54.5 for u in led["unused_at_reset"]))
            self.assertEqual(led["productive_seconds"], 30.0)
            self.assertEqual(led["verified_outcomes"], 1)
            self.assertEqual(led["total_sessions"], 1)
            self.assertEqual(led["idle_reasons"]["no_pending_work"], 1)

    def test_tick_defers_on_low_quota_and_respects_priority_without_llm_calls(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_p = root / "state.json"
            backlog_p = root / "backlog.json"
            lock_p = root / "lock"
            rec_dir = root / "receipts"
            mem_p = root / "mem.sqlite"
            led_p = root / "ledger.json"

            backlog_p.write_text(json.dumps({
                "objectives": [
                    {"id": "exp-first", "status": "pending", "category": "experiment", "prompt": "run exp", "expected_value": 9.0},
                    {"id": "usr-urgent", "status": "pending", "category": "user_task", "prompt": "help user", "expected_value": 4.0},
                ]
            }), encoding="utf-8")

            calls = []

            def _runner(agent, prompt, repo_root, timeout_s=120):
                calls.append((agent, prompt))
                return 0, "verified result", ""

            # 1. Low quota -> ZERO LLM calls
            res_def = adl.tick(
                repo_root=root,
                state_path=state_p,
                backlog_path=backlog_p,
                lock_path=lock_p,
                receipts_dir=rec_dir,
                memory_db_path=mem_p,
                quota_ledger_path=led_p,
                agent_runner=_runner,
                notify_fn=lambda *a, **kw: {"ok": False},
                check_git=False,
                enable_replan=False,
                available_providers=["agy", "codex"],
                quota_provider=_make_quota(codex_5h=5.0, gem_5h=8.0),
            )
            self.assertEqual(res_def["status"], "deferred_quota")
            self.assertFalse(res_def["llm_invoked"])
            self.assertEqual(len(calls), 0)

            # 2. Healthy quota -> picks usr-urgent (tier 1) BEFORE exp-first (tier 4)
            res_run = adl.tick(
                repo_root=root,
                state_path=state_p,
                backlog_path=backlog_p,
                lock_path=lock_p,
                receipts_dir=rec_dir,
                memory_db_path=mem_p,
                quota_ledger_path=led_p,
                agent_runner=_runner,
                notify_fn=lambda *a, **kw: {"ok": False},
                check_git=False,
                enable_replan=False,
                available_providers=["agy", "codex"],
                quota_provider=_make_quota(codex_5h=60.0, gem_5h=80.0, gem_wk=60.0, gem_wk_h=12.0),
            )
            self.assertEqual(res_run["status"], "completed")
            self.assertEqual(res_run["receipt"]["objective_id"], "usr-urgent")
            self.assertEqual(len(calls), 1)
            led = json.loads(led_p.read_text(encoding="utf-8"))
            self.assertEqual(led["idle_reasons"]["all_providers_exhausted_or_reserved"], 1)
            self.assertEqual(led["verified_outcomes"], 1)


if __name__ == "__main__":
    unittest.main()
