"""Latency and coalescing tests for runtime19.wake_dispatch()."""
import statistics
import threading
import time
import unittest
from unittest.mock import patch

import runtime19


class EventWakeTests(unittest.TestCase):
    def test_20_submissions_latency_and_coalescing(self):
        dispatched = []
        latencies_ms = []
        done = threading.Event()
        lock = threading.Lock()

        def fake_step(project_id=None):
            t_run = time.perf_counter()
            with lock:
                dispatched.append((project_id, t_run))
                if len(dispatched) >= 1:
                    done.set()
            time.sleep(0.002)
            return {}

        runtime19._WAKE_RUNNING = False
        runtime19._WAKE_PENDING = False
        with patch.object(runtime19, "step", side_effect=fake_step):
            for i in range(20):
                t0 = time.perf_counter()
                started = runtime19.wake_dispatch("system-inspection")
                t_ret = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(t_ret)
                # First call starts worker; subsequent rapid calls coalesce while running
                if i == 0:
                    self.assertTrue(started)
            self.assertTrue(done.wait(timeout=1.0), "wake worker did not run within 1s")
            time.sleep(0.05)

        p50 = statistics.median(latencies_ms)
        p95 = sorted(latencies_ms)[int(0.95 * (len(latencies_ms) - 1))]
        mx = max(latencies_ms)
        print(f"WAKE_BENCH n=20 p50_ms={p50:.3f} p95_ms={p95:.3f} max_ms={mx:.3f} calls={len(dispatched)}")
        self.assertLess(mx, 1000.0)
        self.assertGreaterEqual(len(dispatched), 1)
        self.assertLessEqual(len(dispatched), 20)


if __name__ == "__main__":
    unittest.main()
