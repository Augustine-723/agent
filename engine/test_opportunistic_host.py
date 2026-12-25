"""Unit tests for engine/opportunistic_host.py."""
import unittest

import opportunistic_host as oh


class TestOpportunisticHost(unittest.TestCase):
    def setUp(self):
        self.hosts = {
            "host_a": {"transport": "local", "python": "/usr/bin/python3", "worker": "/w.py", "gpu": {"enabled": True}},
            "host_b": {"transport": "ssh", "ssh_alias": "rtx4060-worker", "python": "/usr/bin/python3", "worker": "/w.py", "gpu": {"enabled": True}},
        }

    def test_prefers_host_b_when_wsl_ready_and_gpu_idle(self):
        def fake_probe(h):
            return {"reachable": True, "worker_ready": True, "gpu": {"gpu_util_pct": 5.0, "mem_used_mb": 400.0, "mem_total_mb": 8192.0}}
        sel = oh.select_host(self.hosts, needs_gpu=True, probe_fn=fake_probe)
        self.assertEqual(sel["host"], "host_b")

    def test_falls_back_to_host_a_when_host_b_gaming_or_offline(self):
        def fake_probe(h):
            if h["transport"] == "ssh":
                return {"reachable": True, "worker_ready": True, "gpu": {"gpu_util_pct": 88.0, "mem_used_mb": 6500.0, "mem_total_mb": 8192.0}}
            return {"reachable": True, "worker_ready": True, "gpu": {"gpu_util_pct": 10.0, "mem_used_mb": 800.0, "mem_total_mb": 8192.0}}
        sel = oh.select_host(self.hosts, needs_gpu=True, probe_fn=fake_probe)
        self.assertEqual(sel["host"], "host_a")

        def offline_b(h):
            if h["transport"] == "ssh":
                return {"reachable": False, "worker_ready": False, "gpu": None}
            return {"reachable": True, "worker_ready": True, "gpu": {"gpu_util_pct": 10.0, "mem_used_mb": 800.0, "mem_total_mb": 8192.0}}
        self.assertEqual(oh.select_host(self.hosts, needs_gpu=True, probe_fn=offline_b)["host"], "host_a")

    def test_non_gpu_stays_on_local_host_a(self):
        def fake_probe(h):
            return {"reachable": True, "worker_ready": True, "gpu": {"gpu_util_pct": 0.0, "mem_used_mb": 0.0, "mem_total_mb": 8192.0}}
        self.assertEqual(oh.select_host(self.hosts, needs_gpu=False, probe_fn=fake_probe)["host"], "host_a")


if __name__ == "__main__":
    unittest.main()
