"""Failure-first independent acceptance tests for the 4e8fef8 audit (P0 stale-watcher race, P1 latest-version report selection)."""
import asyncio
import base64
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import discord_companion as dc
import discord_live_bot as dlb
import runtime19
import studio


class _RealRTAdapter:
    def __init__(self, project_id: str, task_rows: dict, *, deliverables_fn=None, pub_override=None):
        self.project_id = project_id
        self.task_rows = task_rows
        self._deliverables_fn = deliverables_fn
        self._pub_override = pub_override
        self.pub_calls = 0

    def workspace(self, project_id, after_seq=None, limit=None):
        return {"tasks": list(self.task_rows.values())}

    def get_task(self, project_id, task_id):
        return self.task_rows.get(str(task_id))

    def deliverables(self, project_id, task_id=None):
        if self._deliverables_fn is not None:
            return self._deliverables_fn(project_id, task_id=task_id)
        return runtime19.deliverables(project_id, task_id=task_id)

    @staticmethod
    def _safe_deliverable_name(name):
        return runtime19._safe_deliverable_name(name)

    def deliverable(self, project_id, name, *, task_id=None, version=None):
        return runtime19.deliverable(project_id, name, task_id=task_id, version=version)

    def register_deliverable_bytes(self, project_id, task_id, name, blob):
        self.pub_calls += 1
        if self._pub_override is not None:
            return self._pub_override(project_id, task_id, name, blob)
        b64 = base64.b64encode(bytes(blob)).decode("ascii")
        return runtime19.register_deliverable_bytes(project_id, task_id, name, b64)

    def fetch_artifact_bytes(self, project_id, name, *, task_id=None, version=None, expected_sha256=None, max_bytes=8 * 1024 * 1024):
        candidate, size, sha, ctype = runtime19.open_deliverable(
            project_id, name, task_id=task_id, version=version, expected_sha256=expected_sha256
        )
        return Path(candidate).read_bytes()


class TestRC3_4E8AuditAcceptance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        self.cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="proj-4e8",
        )

    def tearDown(self):
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def _make_companion(self, rt, watcher, db_path):
        return dc.DiscordCompanion(
            self.cfg,
            runtime_mod=rt,
            approval_store=dc.SQLiteApprovalStore(db_path),
            watched_tasks=watcher,
        )

    def test_p0_stale_watcher_cannot_overwrite_pending_verify_or_duplicate_send(self):
        pid = runtime19.project("p0-stale-race", "P0 Stale Watcher Race", "No duplicate send after PENDING_VERIFY")
        db_path = self.tmp / "shared.sqlite"
        tid = "task-race-001"
        long_finding = "LONG AUDIT:\n" + ("Line of verified diagnostic output.\n" * 80)
        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "state": "COMPLETED",
                "result": {"finding": long_finding, "artifacts": []},
            }
        }
        w_init = dc.SQLiteWatchedTasks(db_path)
        w_init.watch(tid, pid, "chan-1", "req-race")

        accepted = []

        async def _run_race():
            gate_a_started = asyncio.Event()
            gate_b_done = asyncio.Event()

            # Watcher A: stalls inside deliverables lookup, then raises RuntimeError
            def _deliv_a(project_id, task_id=None):
                gate_a_started.set()
                import time
                deadline = time.time() + 5.0
                while not gate_b_done.is_set() and time.time() < deadline:
                    time.sleep(0.01)
                raise RuntimeError("delayed lookup 503")

            rt_a = _RealRTAdapter(pid, task_rows, deliverables_fn=_deliv_a)
            w_a = dc.SQLiteWatchedTasks(db_path)
            c_a = self._make_companion(rt_a, w_a, db_path)

            async def _send_a(ch, txt, files):
                accepted.append(("A", txt, files))
                return mock.Mock(id="m-a")

            task_a = asyncio.create_task(
                dlb.process_pending_deliveries(watcher=w_a, rt=rt_a, comp=c_a, send_fn=_send_a, file_factory=lambda b, n: (bytes(b), n))
            )
            await asyncio.wait_for(gate_a_started.wait(), timeout=5.0)

            # Watcher B: publishes & sends; receiver ACCEPTS then raises TimeoutError -> PENDING_VERIFY
            rt_b = _RealRTAdapter(pid, task_rows)
            w_b = dc.SQLiteWatchedTasks(db_path)
            c_b = self._make_companion(rt_b, w_b, db_path)

            async def _send_b(ch, txt, files):
                accepted.append(("B", txt, files))
                raise TimeoutError("ack_lost_after_accept")

            await dlb.process_pending_deliveries(watcher=w_b, rt=rt_b, comp=c_b, send_fn=_send_b, file_factory=lambda b, n: (bytes(b), n))
            self.assertEqual(w_b.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            self.assertEqual(len(accepted), 1)

            # Release Watcher A; its delayed failure MUST NOT overwrite PENDING_VERIFY
            gate_b_done.set()
            await task_a
            self.assertEqual(w_b.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING_VERIFY)

            # Watcher C: fresh instance polls -> MUST NOT blindly send again!
            rt_c = _RealRTAdapter(pid, task_rows)
            w_c = dc.SQLiteWatchedTasks(db_path)
            c_c = self._make_companion(rt_c, w_c, db_path)

            async def _send_c(ch, txt, files):
                accepted.append(("C", txt, files))
                return mock.Mock(id="m-c")

            await dlb.process_pending_deliveries(watcher=w_c, rt=rt_c, comp=c_c, send_fn=_send_c, file_factory=lambda b, n: (bytes(b), n))
            self.assertEqual(len(accepted), 1, f"Duplicate external sends detected: {[x[0] for x in accepted]}")
            self.assertEqual(w_c.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING_VERIFY)

        asyncio.run(_run_race())

        # Direct negative controls on state machine guards
        w_chk = dc.SQLiteWatchedTasks(db_path)
        self.assertFalse(w_chk.mark_blocked_lookup(tid, reason="late_503"))
        self.assertFalse(w_chk.mark_blocked_artifact(tid, reason="late_missing"))
        self.assertEqual(w_chk.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING_VERIFY)

    def test_p1_older_same_sha_newer_agent_report_still_delivers_generated_finding(self):
        pid = runtime19.project("p1-hist-sha", "P1 Historical SHA", "Must deliver current finding alongside latest agent report")
        db_path = self.tmp / "c.sqlite"
        tid = "task-p1-001"
        long_finding = "LONG AUDIT:\n" + ("Line of verified diagnostic output.\n" * 80)
        _, auto_bytes = dc.prepare_report_summary_and_attachment(long_finding)
        auto_sha = hashlib.sha256(auto_bytes).hexdigest()

        # Register report.md v1 (same SHA as auto_bytes) AND report.md v2 (different agent report)
        v1_src = self.tmp / "report.md"
        v1_src.write_bytes(auto_bytes)
        runtime19.register_deliverable(pid, str(v1_src), task_id=tid)

        agent_v2 = b"# Agent Final Report v2\nDIFFERENT CONTENT\n"
        agent_v2_sha = hashlib.sha256(agent_v2).hexdigest()
        v2_src = self.tmp / "report.md"
        v2_src.write_bytes(agent_v2)
        runtime19.register_deliverable(pid, str(v2_src), task_id=tid)

        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "state": "COMPLETED",
                "result": {"finding": long_finding, "artifacts": []},
            }
        }
        rt = _RealRTAdapter(pid, task_rows)
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        watcher.watch(tid, pid, "chan-1", "req-p1")

        sent = []

        async def _send(ch, txt, files):
            sent.append((ch, txt, files))
            return mock.Mock(id="m-p1")

        stats = asyncio.run(
            dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (bytes(b), n))
        )
        self.assertEqual(stats["delivered"], 1)
        self.assertEqual(len(sent), 1)
        sent_shas = {hashlib.sha256(b).hexdigest(): n for b, n in sent[0][2]}
        # Must include BOTH agent's latest report.md v2 AND the generated full finding!
        self.assertIn(agent_v2_sha, sent_shas, f"Missing agent report.md v2: {sent_shas}")
        self.assertIn(auto_sha, sent_shas, f"Missing generated finding attachment: {sent_shas}")
        self.assertEqual(sent_shas[agent_v2_sha], "report.md")
        self.assertEqual(sent_shas[auto_sha], "finding_report.md")

    def test_p1_collision_when_both_report_and_finding_report_owned_by_agent(self):
        pid = runtime19.project("p1-both-owned", "P1 Both Owned", "Collision-safe third name")
        db_path = self.tmp / "c.sqlite"
        tid = "task-p1-002"
        long_finding = "LONG AUDIT:\n" + ("Third-name collision test line.\n" * 80)
        _, auto_bytes = dc.prepare_report_summary_and_attachment(long_finding)
        auto_sha = hashlib.sha256(auto_bytes).hexdigest()

        for fname, content in (("report.md", b"AGENT-R\n"), ("finding_report.md", b"AGENT-FR\n")):
            p = self.tmp / fname
            p.write_bytes(content)
            runtime19.register_deliverable(pid, str(p), task_id=tid)

        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "state": "COMPLETED",
                "result": {"finding": long_finding, "artifacts": []},
            }
        }
        rt = _RealRTAdapter(pid, task_rows)
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        watcher.watch(tid, pid, "chan-1", "req-p1-2")

        sent = []

        async def _send(ch, txt, files):
            sent.append((ch, txt, files))
            return mock.Mock(id="m-p1-2")

        stats = asyncio.run(
            dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (bytes(b), n))
        )
        self.assertEqual(stats["delivered"], 1)
        sent_shas = {hashlib.sha256(b).hexdigest(): n for b, n in sent[0][2]}
        self.assertIn(auto_sha, sent_shas)
        self.assertEqual(sent_shas[auto_sha], f"finding_report_{auto_sha[:8]}.md")
        # Agent files preserved intact
        self.assertIn(hashlib.sha256(b"AGENT-R\n").hexdigest(), sent_shas)
        self.assertIn(hashlib.sha256(b"AGENT-FR\n").hexdigest(), sent_shas)

    def test_p1_forged_pub_response_digest_mismatch_rejected(self):
        pid = runtime19.project("p1-bad-pub", "P1 Bad Pub", "Reject mismatched pub response")
        db_path = self.tmp / "c.sqlite"
        tid = "task-p1-003"
        long_finding = "LONG AUDIT:\n" + ("Defensive pub validation line.\n" * 80)
        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "state": "COMPLETED",
                "result": {"finding": long_finding, "artifacts": []},
            }
        }
        rt = _RealRTAdapter(
            pid,
            task_rows,
            pub_override=lambda proj, t, n, b: {
                "task_id": t,
                "name": n,
                "version": 1,
                "sha256": "0" * 64,
            },
        )
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        watcher.watch(tid, pid, "chan-1", "req-p1-3")

        sent = []

        async def _send(ch, txt, files):
            sent.append((ch, txt, files))
            return mock.Mock(id="m-bad")

        stats = asyncio.run(
            dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (bytes(b), n))
        )
        self.assertEqual(stats["delivered"], 0)
        self.assertEqual(len(sent), 0)
        self.assertNotEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_DELIVERED)


if __name__ == "__main__":
    unittest.main()
