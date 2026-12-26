"""Unit tests for deterministic evidence-based host_health_monitor.py."""
import unittest

import host_health_monitor as hm


class TestHostHealthMonitor(unittest.TestCase):
    def _base_snap(self):
        return {
            "uptime_days": 120.0,  # High uptime ALONE must NOT trigger reboot recommendation!
            "reboot": {"required": False, "packages": []},
            "memory": {"total_mb": 32000, "available_mb": 9000, "used_pct": 71.9},
            "disk_root": {"used_pct": 55.0},
            "cpu_temp_c": 52.0,
            "gpu": {"present": True, "healthy": True, "temp_c": 42.0},
            "failed_units": [],
            "active_workloads": [],
        }

    def test_high_uptime_alone_does_not_recommend_reboot(self):
        res = hm.assess_health(self._base_snap())
        self.assertEqual(res["urgency"], "ok")
        self.assertFalse(res["needs_notification"])
        self.assertIsNone(res["recommendation"])

    def test_reboot_required_with_active_workload_lists_affected_and_waits(self):
        s = self._base_snap()
        s["reboot"] = {"required": True, "packages": ["linux-image-7.0"]}
        s["active_workloads"] = ["dispatch17:proj/abcd1234(RUNNING)"]
        res = hm.assess_health(s)
        self.assertEqual(res["urgency"], "warning")
        self.assertTrue(res["needs_notification"])
        self.assertIn("Wait until active tasks finish", res["recommendation"]["recommended_window"])
        self.assertEqual(res["recommendation"]["affected_workloads"], ["dispatch17:proj/abcd1234(RUNNING)"])

    def test_gpu_fault_high_temp_and_disk_critical(self):
        s1 = self._base_snap()
        s1["gpu"] = {"present": True, "healthy": False, "error": "nvidia_smi_failed"}
        self.assertEqual(hm.assess_health(s1)["urgency"], "critical")

        s2 = self._base_snap()
        s2["disk_root"] = {"used_pct": 93.5}
        self.assertEqual(hm.assess_health(s2)["urgency"], "critical")

        s3 = self._base_snap()
        self.assertEqual(hm.assess_health(s3, mem_declining=True)["urgency"], "warning")


if __name__ == "__main__":
    unittest.main()
