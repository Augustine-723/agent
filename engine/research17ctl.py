"""Trusted local controller for research17. Read request arguments as JSON on stdin."""
import argparse
import json
import sys

import adapters17
import dispatch17
import orchestrator16
import preflight17
import research17
import scheduler15
import studio
import worker17


def setup(*, observe_intersection=False, enable_dispatch=False):
    scheduler15.upsert("research-worker-health", "research_worker_health", "research17", interval_s=60)
    if enable_dispatch:
        scheduler15.upsert("research-agent-dispatch", "research_agent_dispatch", "research17", interval_s=60)
    if observe_intersection:
        orchestrator16.bootstrap_final_cc_2026()
    return scheduler15.list_schedules()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-state", required=True)
    parser.add_argument("--port", required=True, type=int)
    handlers = {
        "pending": research17.pending, "checkpoint": worker17.checkpoint,
        "preflight": preflight17.validate, "sample": worker17.sample, "setup": setup, "project": orchestrator16.upsert_project,
        "heartbeat": research17.heartbeat, "enqueue": research17.enqueue,
        "claim": research17.claim, "report": research17.report,
        "snapshot": research17.snapshot, "tick": scheduler15.tick,
        "capabilities": adapters17.capabilities, "external-register": adapters17.register,
        "external-observe": adapters17.observe, "external-handover": adapters17.handover,
        "dispatch-observe": dispatch17.observe, "dispatch-approve": dispatch17.approve,
        "dispatch-cancel": dispatch17.cancel, "dispatch-status": dispatch17.status,
        "dispatch-tick": lambda: dispatch17.tick(),
    }
    parser.add_argument("action", choices=handlers)
    args = parser.parse_args()
    studio.configure_development(args.dev_state, args.port)
    raw = sys.stdin.read()
    print(json.dumps(handlers[args.action](**(json.loads(raw) if raw.strip() else {})), ensure_ascii=False))


if __name__ == "__main__":
    main()
