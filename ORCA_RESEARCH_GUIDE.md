# Orca-Native DuoAI Research Extension — Installation & Recovery Guide

## 1. Requirements
- **Orca IDE:** `1.4.313+` (`orca-ide` CLI reachable, MIT License)
- **Python:** `>= 3.11` with `mcp` (`FastMCP`) installed (e.g., `/home/augustine/DuoAI-dev/.venv/bin/python`)
- **System tools:** `tmux`, `git`, `ssh` (optional for remote Host B worker), `nvidia-smi` (optional for GPU hosts)
- **No DuoAI web server required** (port `18747` is NOT needed for Orca-native research).

## 2. Backup Existing Orca Config
```bash
TS=$(date +%Y%m%d-%H%M%S)
mkdir -p ~/duo-backups/orca-$TS
cp -a ~/.config/orca/orca-profile-index.json ~/duo-backups/orca-$TS/
[ -d ~/.config/orca/mcp-servers ] && cp -a ~/.config/orca/mcp-servers ~/duo-backups/orca-$TS/
```

## 3. Register MCP Servers & Skills
1. Copy `mcp/duo-research.mcp.json` servers into `~/.config/orca/mcp-servers/.orca/bot-tools.json` (`{"servers": [...]}` format).
2. Link skills into `~/.codex/skills/`:
   ```bash
   ln -sfn "$PWD/skills/autonomous-research" ~/.codex/skills/autonomous-research
   ln -sfn "$PWD/skills/research-hypothesis" ~/.codex/skills/research-hypothesis
   ln -sfn "$PWD/skills/ml-experiment-preflight" ~/.codex/skills/ml-experiment-preflight
   ```
3. Verify discovery:
   ```bash
   orca-ide mcp list
   orca-ide skills installed | grep -E 'autonomous-research|research-hypothesis|ml-experiment-preflight'
   ```

## 4. Dual-Host Configuration (`dual_hosts.json`)
Store outside repositories and model-generated workspaces (e.g., `~/.duo-orca-research/dual_hosts.json`):
- Set `transport: "local"` for Host A (`RTX 2060 SUPER`), `transport: "ssh"` with strict alias `rtx4060-worker` for Host B (`RTX 4060`).
- Every GPU host enforces `max_concurrent_jobs: 1` via kernel `fcntl` lock + `boot_id` + `lease_token`.

## 5. Health Checks & Acceptance Commands
```bash
orca-ide status
python -m unittest discover -s engine -p 'test_dual_host15.py' -v
python -m unittest discover -s engine -p 'test_orca_phase1.py' -v
python -m unittest discover -s engine -p 'test_duo_research_mcp.py' -v
python -m unittest discover -s engine -p 'test_orca_phase4.py' -v
```

## 6. Rollback
```bash
rm -f ~/.codex/skills/autonomous-research ~/.codex/skills/research-hypothesis ~/.codex/skills/ml-experiment-preflight
rm -rf ~/.config/orca/mcp-servers
[ -d ~/duo-backups/orca-<TS>/mcp-servers ] && cp -a ~/duo-backups/orca-<TS>/mcp-servers ~/.config/orca/
```
Existing DuoAI data (`~/.duo/studio.sqlite`) and external research workloads (`final_CC_2026`) are untouched.
