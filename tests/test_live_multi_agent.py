"""Offline contract tests; no real Orca, CLI quota or Docker usage."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "acceptance"))
import live_multi_agent as m
import accounts
import herdr14

CODE = "print('fixture: not executed')\n"


class MultiAgent(unittest.TestCase):
    def fixture(self, *, bad_review=False, quota=False, verified=True):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        threads = []
        # Keep both workers active beyond the filesystem's millisecond timestamp resolution.
        barrier = threading.Barrier(2, timeout=5, action=lambda: time.sleep(0.02))

        def model(provider, name, prompt, **kwargs):
            if "Independently derive" in prompt:
                barrier.wait()
                if quota:
                    raise accounts.Exhausted("quota fixture")
                return json.dumps({"tests": ["empty => 0"]})
            if "Review this candidate" in prompt:
                return json.dumps({"candidate_sha256": "wrong" if bad_review else m.digest(CODE),
                                   "findings": ["fixture"], "tests": ["duplicates"]})
            if "Revise the candidate" not in prompt:
                barrier.wait()
            return json.dumps({"source": CODE})

        def launch(folder, name, argv, workspace):
            thread = threading.Thread(target=herdr14.model_worker, args=(folder,))
            threads.append(thread)
            thread.start()
            return {"exit": 0, "handle": name}

        with patch.dict("os.environ", {"DUO_RUNTIME": "orca"}), \
             patch("live_multi_agent.preflight"), \
             patch("orca14.configuration", return_value=("fixture", str(root))), \
             patch("orca14.launch", side_effect=launch) as transport, \
             patch("accounts.invoke", side_effect=model), \
             patch("live_multi_agent.bench.independent",
                   return_value=[{"matched": verified}] * len(m.bench.hidden_cases())):
            report = m.run(root / "acceptance", 5)
            for thread in threads:
                thread.join(5)
            self.assertEqual(transport.call_count, len(report["calls"]))
        self.assertEqual(json.loads((root / "acceptance/report.json").read_text()), report)
        return report

    def test_pass_and_exact_four_calls(self):
        report = self.fixture()
        self.assertEqual(report["status"], "PASS", report)
        self.assertEqual(len(report["calls"]), 4)
        self.assertTrue(all(report["checks"].values()))

    def test_invalid_review_stops_before_revision(self):
        report = self.fixture(bad_review=True)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(len(report["calls"]), 3)

    def test_quota_blocks_without_duplicate(self):
        report = self.fixture(quota=True)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(len(report["calls"]), 2)
        self.assertTrue(report["calls"][1]["quota"])

    def test_independent_failure_cannot_pass(self):
        self.assertEqual(self.fixture(verified=False)["status"], "FAIL")

    def test_preflight_block_no_calls(self):
        with tempfile.TemporaryDirectory() as tmp, patch("live_multi_agent.preflight", side_effect=ValueError("missing")):
            result = m.run(Path(tmp) / "blocked")
            self.assertEqual(result["status"], "BLOCKED")
            self.assertEqual(result["calls"], [])


if __name__ == "__main__":
    unittest.main()
