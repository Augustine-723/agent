"""End-to-end stdio MCP test running a REAL CPU-only experiment via duo_research_mcp.py."""
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ENGINE = Path(__file__).resolve().parent


def _parse_tool(res):
    if res.isError:
        raise AssertionError(f"MCP tool error: {res.content}")
    text = "".join(getattr(c, "text", "") for c in res.content)
    return json.loads(text)


class DuoResearchMcpE2ETests(unittest.TestCase):
    def test_real_stdio_cpu_research_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            workdir = Path(tmp) / "workdir"
            state.mkdir()
            workdir.mkdir()

            # Seed frozen dataset + CPU experiment script.
            frozen_file = workdir / "config.json"
            frozen_file.write_text(json.dumps({"seed": 42, "baseline": 0.70}), encoding="utf-8")
            frozen_sha = hashlib.sha256(frozen_file.read_bytes()).hexdigest()

            exp_script = workdir / "run_cpu_exp.py"
            exp_script.write_text(
                "import json, os\n"
                "from pathlib import Path\n"
                "out = Path(os.environ['DUO_RUN_DIR']) / 'summary.json'\n"
                "out.write_text(json.dumps({'seed': 42, 'baseline': 0.70, 'candidate': 0.84, 'device': 'cpu'}))\n",
                encoding="utf-8",
            )

            # Register one managed project in isolated SQLite DB.
            sys.path.insert(0, str(ENGINE))
            import studio, runtime19
            old_root = studio.ROOT
            try:
                studio.configure_development(str(state), 18797)
                runtime19.project("mcp-cpu-demo", "MCP CPU Demo", "Verify candidate >= 0.80", mode="AUTONOMOUS")
            finally:
                studio.ROOT = old_root

            # Write dual_hosts.json pointing to local CPU-only worker.
            (state / "dual_hosts.json").write_text(json.dumps({
                "schema_version": 1,
                "hosts": {
                    "host-a-cpu": {
                        "transport": "local",
                        "python": sys.executable,
                        "worker": str(ENGINE / "dual_worker15.py"),
                        "workdir": str(workdir),
                        "role_tags": ["cpu"],
                        "max_jobs": 2,
                        "gpu": {"enabled": False, "max_concurrent_jobs": 1},
                    }
                },
                "profiles": {
                    "cpu-smoke": {
                        "role": "cpu",
                        "gpu": False,
                        "topic": "mcp-cpu-demo",
                        "timeout_s": 30,
                        "artifacts": ["summary.json"],
                        "summary": "summary.json",
                        "frozen": {"config.json": frozen_sha},
                        "argv_by_host": {
                            "host-a-cpu": [sys.executable, str(exp_script)],
                        },
                    }
                },
            }), encoding="utf-8")

            async def run():
                params = StdioServerParameters(
                    command=sys.executable,
                    args=[str(ENGINE / "duo_research_mcp.py"), "--dev-state", str(state), "--port", "18797"],
                    env={"PYTHONPATH": str(ENGINE)},
                )
                async with stdio_client(params) as (reader, writer):
                    async with ClientSession(reader, writer) as session:
                        await session.initialize()
                        tools = {t.name for t in (await session.list_tools()).tools}
                        expected = {
                            "research_status", "research_hypothesis", "research_preflight",
                            "research_dispatch", "research_watch", "research_reconcile",
                            "research_verify_artifact", "research_evaluate", "research_memory_search",
                        }
                        self.assertTrue(expected.issubset(tools), f"missing: {expected - tools}")

                        # 1. Hypothesis
                        hyp = _parse_tool(await session.call_tool("research_hypothesis", {
                            "project_id": "mcp-cpu-demo",
                            "statement": "Candidate policy improves score over 0.70 baseline on seed 42",
                            "rationale": "CPU-only smoke experiment via Orca MCP",
                        }))
                        self.assertEqual(hyp["status"], "active")

                        # 2. Preflight (must pass)
                        pf = _parse_tool(await session.call_tool("research_preflight", {
                            "project_id": "mcp-cpu-demo",
                            "workdir": str(workdir),
                            "frozen": {"config.json": frozen_sha},
                            "artifacts": ["summary.json"],
                            "timeout_s": 30,
                        }))
                        self.assertTrue(pf["ready"], pf)

                        # 3. Dispatch real CPU experiment in detached tmux
                        disp = _parse_tool(await session.call_tool("research_dispatch", {
                            "run_id": "mcp-cpu-001",
                            "profile": "cpu-smoke",
                        }))
                        self.assertIn(disp["state"], ("LAUNCHING", "RUNNING", "COMPLETE"))

                        # 4. Deterministic non-LLM watch loop
                        final_state = disp["state"]
                        for _ in range(30):
                            await session.call_tool("research_watch", {"topic": "mcp-cpu-demo"})
                            st = _parse_tool(await session.call_tool("research_status", {"project_id": "mcp-cpu-demo"}))
                            run_rec = next(r for r in st["runs"] if r["id"] == "mcp-cpu-001")
                            final_state = run_rec["state"]
                            if final_state in ("COMPLETE", "FAILED", "BLOCKED"):
                                break
                            time.sleep(0.3)
                        self.assertEqual(final_state, "COMPLETE", f"run ended in {final_state}")
                        self.assertTrue(run_rec["boot_id"])
                        self.assertTrue(run_rec["lease_token"])

                        # 5. Reconcile does not re-launch completed run
                        rec = _parse_tool(await session.call_tool("research_reconcile", {"run_id": "mcp-cpu-001"}))
                        self.assertEqual(rec["action"], "already_terminal")

                        # 6. Verify artifact SHA-256
                        ver = _parse_tool(await session.call_tool("research_verify_artifact", {
                            "run_id": "mcp-cpu-001",
                            "name": "summary.json",
                        }))
                        self.assertTrue(ver["verified"], ver)

                        # 7. Evaluate baseline vs candidate
                        ev = _parse_tool(await session.call_tool("research_evaluate", {
                            "baseline": 0.70,
                            "candidate": 0.84,
                            "op": ">=",
                            "min_delta": 0.05,
                        }))
                        self.assertEqual(ev["verdict"], "IMPROVED")

                        # 8. Idempotent re-dispatch returns same run without duplication
                        disp2 = _parse_tool(await session.call_tool("research_dispatch", {
                            "run_id": "mcp-cpu-001",
                            "profile": "cpu-smoke",
                        }))
                        self.assertEqual(disp2["state"], "COMPLETE")

            asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
