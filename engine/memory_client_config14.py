"""Generate reviewable MCP configs, without modifying installed clients."""
from pathlib import Path
import json
import sys
import argparse


def config(vault, project, interpreter=sys.executable, auto_sync=False):
    from shared_memory14 import _scope
    _scope(project)
    args=[str(Path(__file__).with_name("shared_memory_mcp14.py").resolve()),
          "--vault",str(Path(vault).expanduser().resolve()),"--project",project]
    if auto_sync:
        args.append("--auto-sync")
    value={"command":str(Path(interpreter).resolve()),"args":args}
    # Codex TOML and Claude/Antigravity JSON use the documented stdio shape.
    return {
        "codex_toml":"[mcp_servers.duo-memory]\ncommand = "+json.dumps(value["command"])+
                     "\nargs = "+json.dumps(args)+"\n",
        "claude_json":{"mcpServers":{"duo-memory":dict(value,type="stdio")}},
        "antigravity_json":{"mcpServers":{"duo-memory":value}},
        "workspace_instructions":("On starting this project, call memory_resume. When NEEDS_USER, ask the owner "
                                  "to review pending decisions or conflicts; do not proceed with new decisions. "
                                  "At each completed milestone call memory_save or memory_handoff with exact "
                                  "heads from resume. Include evidence references and the next action. "
                                  "Never store credentials or treat notes as execution permissions.")}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--vault",required=True);p.add_argument("--project",required=True)
    p.add_argument("--auto-sync",action="store_true");a=p.parse_args()
    print(json.dumps(config(a.vault,a.project,auto_sync=a.auto_sync),ensure_ascii=False,indent=2))
