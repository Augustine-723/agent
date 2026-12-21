"""Release-gate tests for generalized artifact delivery and project isolation."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import runtime19
import studio


class ReleaseGateArtifactAndIsolationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_state = (studio.ROOT, studio.DATA, studio.DB_FILE, studio.PORT) if hasattr(studio, "DB_FILE") else (studio.ROOT, getattr(studio, "PORT", None))
        studio.configure_development(self._tmp.name, 18799)
        runtime19.project("proj-alpha", "Alpha", "Alpha isolated goal", mode="AUTONOMOUS")
        runtime19.project("proj-beta", "Beta", "Beta isolated goal", mode="AUTONOMOUS")
        self.alpha_dir = Path(self._tmp.name) / "workspaces" / "proj-alpha" / "artifacts"
        self.beta_dir = Path(self._tmp.name) / "workspaces" / "proj-beta" / "artifacts"
        self.alpha_dir.mkdir(parents=True)
        self.beta_dir.mkdir(parents=True)

    def tearDown(self):
        studio.ROOT = self._old_state[0]
        if hasattr(studio, "DB_FILE"):
            studio.DATA, studio.DB_FILE, studio.PORT = self._old_state[1], self._old_state[2], self._old_state[3]
        self._tmp.cleanup()

    def test_preview_vs_download_limits_and_binary_artifacts(self):
        (self.alpha_dir / "notes.md").write_text("# Hello\n", encoding="utf-8")
        (self.alpha_dir / "script.py").write_text("print('ok')\n", encoding="utf-8")
        large_text = "x" * (runtime19.PREVIEW_LIMIT + 1024)
        (self.alpha_dir / "big.log").write_text(large_text, encoding="utf-8")
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        (self.alpha_dir / "plot.png").write_bytes(png_bytes)

        items = {it["name"]: it for it in runtime19.deliverables("proj-alpha")}
        self.assertEqual(set(items), {"big.log", "notes.md", "plot.png", "script.py"})
        self.assertTrue(items["notes.md"]["previewable"])
        self.assertTrue(items["script.py"]["previewable"])
        self.assertFalse(items["big.log"]["previewable"])
        self.assertEqual(items["big.log"]["kind"], "text")
        self.assertFalse(items["plot.png"]["previewable"])
        self.assertEqual(items["plot.png"]["kind"], "binary")
        self.assertEqual(items["plot.png"]["sha256"], hashlib.sha256(png_bytes).hexdigest())

        big_meta = runtime19.deliverable("proj-alpha", "big.log")
        self.assertEqual(big_meta["content"], "")
        self.assertEqual(big_meta["bytes"], len(large_text))
        path, size, sha, _ = runtime19.open_deliverable("proj-alpha", "big.log")
        self.assertEqual(size, len(large_text))
        self.assertEqual(sha, hashlib.sha256(path.read_bytes()).hexdigest())

    def test_secret_symlink_traversal_and_cross_project_isolation(self):
        (self.alpha_dir / "alpha_only.md").write_text("alpha", encoding="utf-8")
        (self.alpha_dir / "_internal.md").write_text("scratch", encoding="utf-8")
        (self.alpha_dir / ".env").write_text("SECRET=1", encoding="utf-8")
        (self.alpha_dir / "api_token.json").write_text("{}", encoding="utf-8")
        (self.alpha_dir / "server_key.pem").write_text("KEY", encoding="utf-8")
        secret_src = Path(self._tmp.name) / "outside.txt"
        secret_src.write_text("outside", encoding="utf-8")
        (self.alpha_dir / "link.txt").symlink_to(secret_src)

        names = [it["name"] for it in runtime19.deliverables("proj-alpha")]
        self.assertEqual(names, ["alpha_only.md"])

        for bad in ("_internal.md", ".env", "api_token.json", "server_key.pem", "link.txt", "../proj-beta/artifacts/x.md"):
            with self.assertRaises(ValueError):
                runtime19.open_deliverable("proj-alpha", bad)

        with self.assertRaises(ValueError):
            runtime19.open_deliverable("proj-beta", "alpha_only.md")
        self.assertEqual(runtime19.deliverables("proj-beta"), [])


if __name__ == "__main__":
    unittest.main()
