"""Isolated end-to-end acceptance tests for duo_finance_mcp + stock_rl.on_demand_q (9256fcb)."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

FIN_PY = "/home/augustine/openbot-sandbox/.venv-finance/bin/python"
SERVER = str(Path(__file__).resolve().parent / "duo_finance_mcp.py")


class TestDuoFinanceMCP(unittest.TestCase):
    def test_real_stdio_mcp_tools_paired_q_paper_ledger_and_dqn_status(self):
        with tempfile.TemporaryDirectory() as td:
            params = StdioServerParameters(
                command=FIN_PY,
                args=[SERVER, "--state-dir", td],
                env={
                    **os.environ,
                    "PYTHONDONTWRITEBYTECODE": "1",
                    "DUO_STOCK_RL_ROOT": "/home/augustine/openbot-sandbox/stock-rl-q",
                },
            )

            async def flow():
                async with stdio_client(params) as (r, w):
                    async with ClientSession(r, w) as s:
                        await s.initialize()
                        tools = sorted(t.name for t in (await s.list_tools()).tools)
                        for req in (
                            "finance_analyze_stock",
                            "finance_paired_q",
                            "finance_compare_strategies",
                            "finance_paper_trade_record",
                            "finance_paper_trade_list",
                            "finance_dqn_status",
                        ):
                            self.assertIn(req, tools)

                        # 1. Honest frozen DQN audit
                        dqn = json.loads((await s.call_tool("finance_dqn_status", {})).content[0].text)
                        self.assertEqual(dqn["checkpoints_found"], 12)
                        self.assertFalse(dqn["inference_ready"])
                        self.assertFalse(dqn["retraining_performed"])

                        # 2. Real TWSE 3017 paired Monte Carlo Q (reusing 9256fcb!)
                        q_res = await s.call_tool("finance_paired_q", {
                            "stock_id": "3017",
                            "current_position": "Cash",
                            "execution": "after_hours_fixed",
                            "horizon": 5,
                            "simulations": 10000,
                            "seed": 42,
                        })
                        self.assertFalse(getattr(q_res, "isError", False), q_res.content[0].text)
                        q_json = json.loads(q_res.content[0].text)
                        self.assertEqual(q_json["q_value_kind"], "finite_horizon_paired_monte_carlo")
                        self.assertFalse(q_json["dqn_neural_q_included"])
                        self.assertIn("paired_q", q_json)

                        # 3. Same seed reproducibility check
                        q_res2 = await s.call_tool("finance_paired_q", {
                            "stock_id": "3017",
                            "current_position": "Cash",
                            "execution": "after_hours_fixed",
                            "horizon": 5,
                            "simulations": 10000,
                            "seed": 42,
                        })
                        self.assertEqual(
                            q_json["paired_q"].get("scenarios"),
                            json.loads(q_res2.content[0].text)["paired_q"].get("scenarios"),
                        )

                        # 4. Append-only paper observation + list
                        pt = json.loads((await s.call_tool("finance_paper_trade_record", {
                            "trade_id": "obs-mcp-3017",
                            "stock_id": "3017",
                            "direction": "WAIT_NO_TRADE",
                            "execution_scenario": "after_hours_fixed",
                            "decision_ts": "2026-12-29T10:25:00+08:00",
                            "entry_price": 2435.0,
                            "rationale": "Isolated MCP Phase acceptance observation.",
                        })).content[0].text)
                        self.assertEqual(pt["entry_kind"], "OBSERVATION")
                        lst = json.loads((await s.call_tool("finance_paper_trade_list", {})).content[0].text)
                        self.assertEqual(lst["count"], 1)

                        # 5. Print concise evidence
                        print("\nDUO_FINANCE_MCP_EVIDENCE:", json.dumps({
                            "tools": tools,
                            "dqn_checkpoints": dqn["checkpoints_found"],
                            "latest_bar": q_json["latest_completed_bar"],
                            "paired_q_status": q_json["paired_q"].get("status"),
                            "matched_paths": q_json["paired_q"].get("matched_path_count") or q_json["paired_q"].get("matched_count"),
                            "paired_q_keys": sorted(q_json["paired_q"].keys()),
                        }, ensure_ascii=False, indent=2))

            asyncio.run(flow())


if __name__ == "__main__":
    unittest.main()
