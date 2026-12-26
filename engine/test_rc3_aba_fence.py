"""Deterministic acceptance test for the authoritative-absence ABA fence on RC3."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import discord_companion as dc
import discord_live_bot as dlb


class TestRC3ABAFence(unittest.TestCase):
    def test_stale_strong_absence_proof_for_attempt_1_cannot_reset_attempt_2(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "shared.sqlite"
            cfg = dc.DiscordAuthConfig(
                owner_user_ids=frozenset({"owner-1"}),
                allowed_channel_ids=frozenset({"chan-1"}),
                approval_secret="test-secret",
                allow_dm=False,
                default_project_id="proj-aba",
            )
            tid = "task-aba-1"
            proj = "proj-aba"
            rt = mock.Mock()
            rt.workspace.return_value = {
                "tasks": [{
                    "task_id": tid,
                    "project_id": proj,
                    "state": "COMPLETED",
                    "result": {"finding": "ok", "artifacts": []},
                }]
            }
            rt.deliverables.return_value = []
            rt.register_deliverable_bytes = None

            w_init = dc.SQLiteWatchedTasks(db_path)
            w_init.watch(tid, proj, "chan-1", "req-aba")

            accepted = []

            async def _run():
                # 1. Attempt 1 times out WITHOUT acceptance -> PENDING_VERIFY (attempt_count=1)
                w1 = dc.SQLiteWatchedTasks(db_path)
                c1 = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=dc.SQLiteApprovalStore(db_path), watched_tasks=w1)

                async def _send_timeout_no_accept(ch, txt, files):
                    raise TimeoutError("timeout_attempt_1")

                await dlb.process_pending_deliveries(
                    watcher=w1, rt=rt, comp=c1, send_fn=_send_timeout_no_accept, now_ts=1_700_000_000.0
                )
                row1 = w1.get_task(tid)
                self.assertEqual(row1["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
                self.assertEqual(row1["attempt_count"], 1)

                # 2. Both A and B fetch attempt 1's strong-absence proof; pause A
                a_captured = asyncio.Event()
                b_done = asyncio.Event()

                async def _reconcile_a(item):
                    a_captured.set()
                    await b_done.wait()
                    return {
                        "found": False,
                        "status": "absent",
                        "authoritative": True,
                        "scan_provenance": {
                            "complete_scan": True,
                            "permission_ok": True,
                            "consistency": "strong",
                            "scope": f"ch:{item['channel_id']}/task:{item['task_id']}",
                            "checked_at": 1_700_000_020.0,
                        },
                    }

                w_a = dc.SQLiteWatchedTasks(db_path)
                c_a = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=dc.SQLiteApprovalStore(db_path), watched_tasks=w_a)
                task_a = asyncio.create_task(
                    dlb.process_pending_deliveries(
                        watcher=w_a,
                        rt=rt,
                        comp=c_a,
                        send_fn=_send_timeout_no_accept,
                        reconcile_fn=_reconcile_a,
                        now_ts=1_700_000_020.0,
                    )
                )
                await asyncio.wait_for(a_captured.wait(), timeout=5.0)

                # 3. B applies valid strong absence for attempt 1 -> PENDING
                async def _reconcile_b(item):
                    return {
                        "found": False,
                        "status": "absent",
                        "authoritative": True,
                        "scan_provenance": {
                            "complete_scan": True,
                            "permission_ok": True,
                            "consistency": "strong",
                            "scope": f"ch:{item['channel_id']}/task:{item['task_id']}",
                            "checked_at": 1_700_000_021.0,
                        },
                    }

                w_b = dc.SQLiteWatchedTasks(db_path)
                c_b = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=dc.SQLiteApprovalStore(db_path), watched_tasks=w_b)
                await dlb.process_pending_deliveries(
                    watcher=w_b,
                    rt=rt,
                    comp=c_b,
                    send_fn=_send_timeout_no_accept,
                    reconcile_fn=_reconcile_b,
                    now_ts=1_700_000_021.0,
                )
                self.assertEqual(w_b.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING)

                # 4. Attempt 2 IS accepted by receiver, then ACK lost -> PENDING_VERIFY (attempt_count=2)
                async def _send_accept_lost_ack(ch, txt, files):
                    accepted.append(txt)
                    raise TimeoutError("ack_lost_attempt_2")

                await dlb.process_pending_deliveries(
                    watcher=w_b,
                    rt=rt,
                    comp=c_b,
                    send_fn=_send_accept_lost_ack,
                    now_ts=1_700_000_050.0,
                )
                row2 = w_b.get_task(tid)
                self.assertEqual(row2["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
                self.assertEqual(row2["attempt_count"], 2)
                self.assertEqual(len(accepted), 1)

                # 5. Release A's stale proof from attempt 1 -> MUST BE REFUSED (row stays PENDING_VERIFY, attempt_count=2)
                b_done.set()
                await task_a
                row_after_a = w_b.get_task(tid)
                self.assertEqual(row_after_a["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
                self.assertEqual(row_after_a["attempt_count"], 2)

                # 6. Fresh poll C cannot send a duplicate message!
                async def _send_c(ch, txt, files):
                    accepted.append(txt)
                    return mock.Mock(id="m-dup")

                w_c = dc.SQLiteWatchedTasks(db_path)
                c_c = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=dc.SQLiteApprovalStore(db_path), watched_tasks=w_c)
                await dlb.process_pending_deliveries(watcher=w_c, rt=rt, comp=c_c, send_fn=_send_c, now_ts=1_700_000_060.0)
                self.assertEqual(len(accepted), 1)

            asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
