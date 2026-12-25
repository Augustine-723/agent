"""Unit & concurrency tests for shared SQLite objective coordination (swarm_coord.py)."""
import pathlib
import tempfile
import threading
import unittest

import swarm_coord as sc


class TestSwarmCoord(unittest.TestCase):
    def test_atomic_claim_prevents_duplicate_owner_and_recovers_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "coord.sqlite"
            ok1, r1 = sc.claim_objective("RI-004", owner="agy-interactive", worktree="/w1", branch="feat/a", db_path=db, now=100.0)
            self.assertTrue(ok1)
            self.assertEqual(r1, "claimed")

            # Scheduled autodev worker MUST NOT claim the same active objective
            ok2, r2 = sc.claim_objective("RI-004", owner="autodev-worker", worktree="/w2", branch="feat/b", db_path=db, now=110.0)
            self.assertFalse(ok2)
            self.assertEqual(r2, "claimed_by:agy-interactive")

            # Non-owner cannot release
            self.assertFalse(sc.release_objective("RI-004", owner="autodev-worker", db_path=db))

            # Stale recovery frees crashed owner safely
            self.assertEqual(sc.recover_stale_claims(stale_after_s=300.0, db_path=db, now=500.0), 1)
            ok3, r3 = sc.claim_objective("RI-004", owner="autodev-worker", worktree="/w2", branch="feat/b", db_path=db, now=501.0)
            self.assertTrue(ok3)
            self.assertEqual(r3, "claimed")

    def test_barrier_concurrent_claim_exactly_one_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "race.sqlite"
            barrier = threading.Barrier(4)
            winners = []
            wlock = threading.Lock()

            def worker(idx):
                barrier.wait()
                ok, _ = sc.claim_objective("OBJ-RACE", owner=f"w-{idx}", worktree=f"/w{idx}", branch=f"b-{idx}", db_path=db)
                with wlock:
                    winners.append(ok)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(sum(1 for w in winners if w), 1)


if __name__ == "__main__":
    unittest.main()
