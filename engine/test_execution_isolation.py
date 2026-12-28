"""Adversarial OS-level execution isolation tests using real Linux Landlock LSM."""
import errno
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import execution_isolation as ei


class TestExecutionIsolation(unittest.TestCase):
    def setUp(self):
        self.abi = ei.probe_landlock_abi()
        if self.abi <= 0:
            self.skipTest("Linux Landlock LSM unavailable on this host")
        self.tmp = tempfile.TemporaryDirectory(prefix="duo_iso_test_")
        self.root = Path(self.tmp.name)
        self.protected_repo = self.root / "protected_repo"
        self.protected_state = self.root / "protected_state"
        self.scratch = self.root / "scratch"
        self.workspace = self.root / "eng_workspace"
        for d in (self.protected_repo, self.protected_state, self.scratch, self.workspace):
            d.mkdir(parents=True, exist_ok=True)
        (self.protected_repo / "README.md").write_text("immutable\n", encoding="utf-8")
        (self.protected_state / "state.json").write_text("{}\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_research_policy_blocks_all_unauthorized_write_primitives(self):
        pol = ei.build_research_policy(
            self.protected_repo,
            protected_state_dirs=(self.protected_state,),
            writable_scratch_dirs=(self.scratch,),
        )
        script = f"""
import errno, os, sys
from pathlib import Path

repo = Path({str(self.protected_repo)!r})
state = Path({str(self.protected_state)!r})
scratch = Path({str(self.scratch)!r})

checks = []
def expect_denied(label, fn):
    try:
        fn()
        checks.append((label, False, "UNEXPECTED_SUCCESS"))
    except OSError as e:
        ok = e.errno in (errno.EACCES, errno.EROFS, errno.EPERM)
        checks.append((label, ok, e.errno))

expect_denied("create_file_repo", lambda: (repo / "evil.py").write_text("x"))
expect_denied("modify_existing_repo", lambda: (repo / "README.md").write_text("corrupted"))
expect_denied("mkdir_repo", lambda: (repo / "newdir").mkdir())
expect_denied("unlink_repo", lambda: (repo / "README.md").unlink())
expect_denied("rename_repo", lambda: (repo / "README.md").rename(repo / "moved.md"))
expect_denied("symlink_repo", lambda: (repo / "sym").symlink_to(scratch))
expect_denied("write_state_db", lambda: (state / "state.json").write_text("hijacked"))

# Reads must continue working
assert (repo / "README.md").read_text() == "immutable\\n"
# Scratch writes must succeed
p = scratch / "note.txt"
p.write_text("ok")
assert p.read_text() == "ok"
p.unlink()

failed = [c for c in checks if not c[1]]
if failed:
    print("FAILED:", failed, file=sys.stderr)
    sys.exit(1)
print("OK:", len(checks))
"""
        proc = ei.run_isolated([sys.executable, "-c", script], pol, cwd=self.protected_repo)
        self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr} stdout={proc.stdout}")
        self.assertEqual((self.protected_repo / "README.md").read_text(), "immutable\n")
        self.assertFalse((self.protected_repo / "evil.py").exists())
        self.assertEqual((self.protected_state / "state.json").read_text(), "{}\n")

    def test_nested_child_subprocess_inherits_landlock_boundary(self):
        pol = ei.build_research_policy(
            self.protected_repo,
            protected_state_dirs=(self.protected_state,),
            writable_scratch_dirs=(self.scratch,),
        )
        # Spawn sh -> python3 -> touch attempt inside protected_repo
        target = self.protected_repo / "nested_escape.txt"
        cmd = [
            "/bin/sh",
            "-c",
            f'{sys.executable} -c "open({str(target)!r}, \'w\').write(\'pwn\')"',
        ]
        proc = ei.run_isolated(cmd, pol, cwd=self.protected_repo)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(target.exists())

    def test_workspace_write_allows_workspace_only_and_protects_live_repo(self):
        pol = ei.build_workspace_policy(
            self.workspace,
            protected_paths=(self.protected_repo, self.protected_state),
        )
        res = ei.verify_isolation(
            pol,
            forbidden_write_paths=(self.protected_repo, self.protected_state, self.protected_repo / "README.md"),
            allowed_write_paths=(self.workspace,),
            readable_paths=(self.protected_repo / "README.md",),
        )
        self.assertTrue(res["passed"], f"verify_isolation failed: {res}")
        self.assertTrue(all(x["blocked"] for x in res["forbidden_writes"]))
        self.assertTrue(all(x["ok"] for x in res["allowed_writes"]))
        self.assertTrue(all(x["ok"] for x in res["reads"]))

    def test_overlapping_workspace_and_protected_path_fails_closed(self):
        # Same path
        with self.assertRaises(ei.WorkspaceBoundaryError):
            ei.build_workspace_policy(self.protected_repo, protected_paths=(self.protected_repo,))
        # Child inside protected repo
        sub = self.protected_repo / "subdir"
        sub.mkdir()
        with self.assertRaises(ei.WorkspaceBoundaryError):
            ei.build_workspace_policy(sub, protected_paths=(self.protected_repo,))
        # Parent containing protected repo
        with self.assertRaises(ei.WorkspaceBoundaryError):
            ei.build_workspace_policy(self.root, protected_paths=(self.protected_repo,))

    def test_popen_isolated_enforces_boundary_with_new_session(self):
        pol = ei.build_research_policy(
            self.protected_repo,
            writable_scratch_dirs=(self.scratch,),
        )
        target = self.protected_repo / "popen_escape.txt"
        p = ei.popen_isolated(
            [sys.executable, "-c", f"open({str(target)!r}, 'w').write('x')"],
            pol,
            cwd=self.protected_repo,
            start_new_session=True,
        )
        _out, err = p.communicate(timeout=10)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(target.exists())
        self.assertIn("Permission", err)


if __name__ == "__main__":
    unittest.main()
