import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest

from mcp.server.fastmcp.exceptions import ToolError

from shared_memory14 import REFERENCE_MISMATCH, Vault
from shared_memory_mcp14 import server


ALPHA = "project-alpha"
BETA = "project-beta"
ASSERTION_MISMATCH = "PROJECT_NAMESPACE_MISMATCH: caller assertion does not match bound project"


class MemoryIsolationTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.vault = Vault(self.root / "vault")
        self.alpha = server(self.vault, ALPHA)
        self.beta = server(self.vault, BETA)

    def call(self, mcp, tool, **arguments):
        result = asyncio.run(mcp.call_tool("memory_" + tool, arguments))
        blocks = result[0] if isinstance(result, tuple) else result
        values = [json.loads(block.text) for block in blocks]
        return values if tool == "search" else values[0]

    def snapshot(self):
        return {
            path.relative_to(self.vault.root): (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
            for path in self.vault.root.rglob("*")
        }

    def test_alpha_save_resume(self):
        self.check_save_resume(self.alpha, ALPHA)

    def test_beta_save_resume(self):
        self.check_save_resume(self.beta, BETA)

    def check_save_resume(self, mcp, project):
        saved = self.call(mcp, "save", text="Synthetic progress", expected_project=project)
        progress = self.call(mcp, "resume")["project"]["progress"]
        self.assertEqual([entry["ref"] for entry in progress], [saved["ref"]])
        self.assertEqual(progress[0]["project"], project)

    def test_alpha_cannot_read_beta_by_ref(self):
        ref = self.call(self.beta, "save", text="Confidential Beta progress")["ref"]
        with self.assertRaisesRegex(ValueError, REFERENCE_MISMATCH):
            self.vault.entries(ALPHA, ref=ref)
        with self.assertRaisesRegex(ToolError, REFERENCE_MISMATCH) as error:
            self.call(self.alpha, "read", ref=ref)
        self.assertNotIn(BETA, str(error.exception))
        self.assertNotIn("Confidential", str(error.exception))

    def test_alpha_cannot_discover_beta_via_search(self):
        self.call(self.beta, "save", text="Peculiar beta metric")
        personal = self.vault.folder(None)
        personal.mkdir()
        (personal / "PROFILE.md").write_text("Peculiar personal metric", encoding="utf-8")
        self.assertFalse(self.call(self.alpha, "search", query="peculiar"))
        self.assertNotIn("personal", self.call(self.alpha, "read", personal=True))

    def test_alpha_cannot_resume_beta_handoffs(self):
        self.call(self.beta, "handoff", text="Beta work", expected=[])
        self.assertEqual(self.call(self.alpha, "resume", project_id=BETA)["heads"], [])
        self.assertEqual(self.call(self.beta, "resume")["heads"][0]["text"], "Beta work")

    def test_alpha_cannot_use_beta_parent(self):
        foreign = self.call(self.beta, "handoff", text="Beta work", expected=[])["ref"]
        with self.assertRaisesRegex(ToolError, REFERENCE_MISMATCH):
            self.call(self.alpha, "handoff", text="Invalid parent", expected=[foreign])
        self.assertEqual(self.vault.entries(ALPHA), [])
        self.vault._append(ALPHA, "handoff", "Historical foreign link", [foreign])
        with self.assertRaisesRegex(ValueError, REFERENCE_MISMATCH):
            self.vault.resume(ALPHA)

    def test_forged_assertion_rejected_on_all_tools(self):
        for name, args in (
            ("status", {}), ("resume", {}), ("save", {"text": "test"}),
            ("handoff", {"text": "test", "expected": []}), ("read", {}), ("search", {"query": "test"}),
        ):
            with self.subTest(tool=name), self.assertRaisesRegex(ToolError, ASSERTION_MISMATCH):
                self.call(self.alpha, name, expected_project=BETA, **args)
        self.assertFalse(self.vault.root.exists())

    def test_missing_and_reserved_bindings_fail_closed(self):
        for project in (None, "", " ", "alpha/beta", "../alpha", "alpha.", "default", "global", "shared", "personal", "Default"):
            with self.subTest(project=project), self.assertRaises(ValueError):
                server(self.vault, project)
        for args in ([], ["--project", "global"]):
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("shared_memory_mcp14.py")),
                 "--vault", str(self.vault.root), *args], capture_output=True, timeout=10
            )
            self.assertEqual(proc.returncode, 2)
        self.assertFalse(self.vault.root.exists())

    def test_concurrent_writes_do_not_fork_or_mix_projects(self):
        first = self.vault.handoff(ALPHA, "Starting head", [])
        barrier = Barrier(12, timeout=10)

        def write(index):
            vault = Vault(self.vault.root)
            barrier.wait()
            if index >= 4:
                return vault.save(BETA if index % 2 else ALPHA, f"Progress {index}")
            try:
                return vault.handoff(ALPHA, f"Candidate {index}", [first])
            except ValueError as exc:
                if str(exc) != "handoff changed or conflict exists; resume and ask user":
                    raise
                return None

        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(write, range(12)))
        winners = [ref for ref in results[:4] if ref]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.vault.status(ALPHA)["heads"], winners)
        self.assertEqual(self.vault.status(ALPHA)["entries"], 6)
        self.assertEqual(self.vault.status(BETA)["entries"], 4)
        self.assertCountEqual([entry["ref"] for entry in self.vault.entries(BETA)], results[5::2])

    def test_same_project_codex_gemini_handoffs(self):
        gemini = server(Vault(self.vault.root), ALPHA)
        first = self.call(self.alpha, "handoff", text="Codex update", expected=[])["ref"]
        self.assertEqual(self.call(gemini, "status")["heads"], [first])
        second = self.call(gemini, "handoff", text="Gemini update", expected=[first])["ref"]
        self.assertEqual(self.call(self.alpha, "resume")["heads"][0]["ref"], second)

    def test_read_only_audit_keeps_legacy_records_intact(self):
        self.vault.save("shared", "Historical shared record")
        beta = self.vault.handoff(BETA, "Beta handoff", [])
        missing = "0" * 32 + ":" + "0" * 64
        self.vault._append(ALPHA, "handoff", "Historical malformed links", [beta, missing])
        before = self.snapshot()
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("shared_memory_cli14.py")),
             "--vault", str(self.vault.root), "audit"], capture_output=True, check=True, timeout=10
        )
        report = json.loads(proc.stdout)
        self.assertEqual(report, self.vault.audit())
        self.assertEqual([issue["parent"] for issue in report["cross_project_parent_links"]], [beta])
        self.assertCountEqual([issue["parent"] for issue in report["orphaned_handoffs"]], [beta, missing])
        self.assertIn(self.vault.folder("shared").relative_to(self.vault.root).as_posix(), report["invalid_bindings"])
        self.assertEqual(self.snapshot(), before)

    def test_restart_preserves_binding(self):
        saved = self.call(self.alpha, "save", text="Persistent Alpha")
        restarted = server(Vault(self.vault.root), ALPHA)
        self.assertEqual(self.call(restarted, "read", ref=saved["ref"], expected_project=ALPHA)["project"], ALPHA)
        with self.assertRaisesRegex(ToolError, ASSERTION_MISMATCH):
            self.call(restarted, "status", expected_project=BETA)

    def test_audit_flags_ambiguous_ownership_without_migration(self):
        ref = self.vault.save(ALPHA, "Text that mentions project-beta")
        original = self.vault.folder(ALPHA, "entries", ref.split(":")[0] + ".md")
        copy = self.vault.folder(BETA, "entries", original.name)
        copy.parent.mkdir(parents=True)
        copy.write_bytes(original.read_bytes())
        before = self.snapshot()
        report = self.vault.audit()
        self.assertIn(copy.relative_to(self.vault.root).as_posix(), report["ambiguous_ownership"])
        self.assertIn(ref, report["ambiguous_ownership"])
        self.assertEqual(self.snapshot(), before)

    def test_artifact_refs_stay_inside_project(self):
        folder = self.vault.folder(ALPHA)
        folder.mkdir(parents=True)
        (folder / "escape").symlink_to(self.root, target_is_directory=True)
        (folder / "dangling").symlink_to(self.root / "missing")
        validate = self.vault.validate_artifact_ref
        self.assertEqual(validate(ALPHA, f"artifact://{ALPHA}/reports/data.csv"), "reports/data.csv")
        self.assertEqual(validate(ALPHA, "reports/data.csv"), "reports/data.csv")
        for ref in ("../data", "reports/../data", "/etc/passwd", r"reports\data",
                    "escape/data", "dangling", f"artifact://{BETA}/data",
                    f"artifact://{ALPHA}/%2e%2e/data", "file:///etc/passwd"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                validate(ALPHA, ref)


if __name__ == "__main__":
    unittest.main()
