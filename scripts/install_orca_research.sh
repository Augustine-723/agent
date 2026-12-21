#!/usr/bin/env bash
set -euo pipefail

# Minimal, backup-safe installer for the Orca-native DuoAI Research Extension.
# Does NOT modify Orca Core, ~/.duo/studio.sqlite, or active training workloads.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${DUO_PYTHON:-/home/augustine/DuoAI-dev/.venv/bin/python}"
STATE_DIR="${DUO_ORCA_STATE:-$HOME/.duo-orca-research}"
ORCA_MCP_DIR="$HOME/.config/orca/mcp-servers/.orca"
SKILLS_DIR="$HOME/.codex/skills"
SKILLS=(autonomous-research research-hypothesis ml-experiment-preflight)

if [[ "${1:-}" == "--rollback" ]]; then
  for s in "${SKILLS[@]}"; do
    rm -f "$SKILLS_DIR/$s"
  done
  rm -rf "$HOME/.config/orca/mcp-servers"
  echo "Rolled back Orca research MCP & skills links. Data in $STATE_DIR preserved."
  exit 0
fi

# Backup existing MCP config if present
if [[ -f "$ORCA_MCP_DIR/bot-tools.json" ]]; then
  BK="$HOME/duo-backups/orca-rc-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$BK"
  cp -a "$ORCA_MCP_DIR/bot-tools.json" "$BK/"
  echo "Backed up existing bot-tools.json to $BK/"
fi

mkdir -p "$ORCA_MCP_DIR" "$SKILLS_DIR"
cat > "$ORCA_MCP_DIR/bot-tools.json" <<JSON
{
  "servers": [
    {
      "name": "duo-research",
      "command": "$PYTHON_BIN",
      "args": [
        "$REPO_ROOT/engine/duo_research_mcp.py",
        "--dev-state",
        "$STATE_DIR"
      ],
      "env": {
        "PYTHONPATH": "$REPO_ROOT/engine"
      }
    },
    {
      "name": "duo-memory",
      "command": "$PYTHON_BIN",
      "args": [
        "$REPO_ROOT/engine/shared_memory_mcp14.py",
        "--project",
        "duo-orca-research"
      ],
      "env": {
        "PYTHONPATH": "$REPO_ROOT/engine"
      }
    }
  ]
}
JSON

for s in "${SKILLS[@]}"; do
  ln -sfn "$REPO_ROOT/skills/$s" "$SKILLS_DIR/$s"
done

echo "=== Verifying Orca Discovery ==="
orca-ide mcp list
orca-ide skills installed | grep -E 'autonomous-research|research-hypothesis|ml-experiment-preflight' || true
echo "Done. No DuoAI web server required."
