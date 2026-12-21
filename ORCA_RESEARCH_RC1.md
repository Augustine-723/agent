# Orca-Native DuoAI Research Extension — Release Candidate 1 (`RC1`)

**Branch:** `release/orca-research-rc1`  
**Install path:** `/home/augustine/orca-research-rc1`  
**Target Orca:** `orca-ide 1.4.313+` (`MIT License`, **zero Orca Core patches, zero standalone web server**)

## 1. Quick Start — Launch a Research Project Directly from Orca
```bash
# 1. Start a live Orca agent session with duo-research + duo-memory + autonomous-research skill
orca-ide agent launch --agent codex --surface chat \
  --worktree path:/path/to/your/project \
  --prompt "Follow the autonomous-research skill. Inspect this project read-only first, propose a hypothesis and paired-seed evaluation protocol, run research_preflight, and stop before launching any GPU training." \
  --json

# 2. Optional second independent reviewer (Antigravity/Gemini)
orca-ide agent launch --agent antigravity --surface chat \
  --worktree path:/path/to/your/project \
  --prompt "Call duo-memory.memory_resume(), independently critique Codex's proposal, and save consensus via duo-memory.memory_handoff." \
  --json
```

## 2. Install, Verify & Rollback
```bash
# Install / update (backs up existing bot-tools.json automatically)
/home/augustine/orca-research-rc1/scripts/install_orca_research.sh

# Health checks
orca-ide status
orca-ide mcp list
orca-ide skills installed | grep -E 'autonomous-research|research-hypothesis|ml-experiment-preflight'

# Rollback (preserves ~/.duo/studio.sqlite and ~/.duo-orca-research/)
/home/augustine/orca-research-rc1/scripts/install_orca_research.sh --rollback
```

## 3. Native Orca Capabilities Reused
- **UI & Sessions:** Orca desktop/mobile UI, `structured` chat sessions, `orca-ide agent launch / send / wait / read`.
- **Workspaces & Git:** Orca worktrees, PTY/terminal, source control, GitHub integration.
- **Agents, Accounts & Usage:** Orca `codex`, `antigravity`, `copilot` CLI management, `orca-ide account list / select`.
- **Extensions:** Orca native MCP (`~/.config/orca/mcp-servers/.orca/bot-tools.json`) & skills (`~/.codex/skills/`).
- **Daemon & Notifications:** `orcad` detached runtime (works even when `desktopWindowStatus: blocked`).

## 4. Verified Multi-Agent Research Evidence (`LIVE_MULTI_AGENT_RESEARCH: PASS`)
Two **distinct** native Orca providers collaborated via shared persistent `duo-memory` MCP on `/home/augustine/final_CC_2026` (**100% read-only** — zero files modified, zero training launched):
1. **Codex (`6879399c-8a1e-4658-9b2e-a8b8f25e6aad`)** — proposal ref `a218664627a44797883763e15dc2c8ce`.
2. **Antigravity (`8956c2a5-9116-427f-bad3-1a0a906e649c`)** — independent critique ref `27c89b81a98e466a9d8107050a965af4:423b5e8bb6ff5cee5fc52421c82bb2d4641a6279af9bd070f420d32e6e1dad36` (caught path mismatch, reversed baseline/candidate roles, TF thread count default `2`, `op='max'` bug → `op='>='`, and binary paired McNemar/Newcombe cross-check).
3. **Codex (`6879399c-8a1e-4658-9b2e-a8b8f25e6aad`, via `orca-ide agent send` + `agent wait`)** — resolved all 4 points into final consensus handoff **`a9783e2d35934ad29089556ea7784ff1`**:
   - Baseline: E72 `submission_2026_final/submission/model2`
   - Candidate: R6 `final_delivery/formal_submission/submission/model1`
   - Compute: 1 logical core, `TF_NUM_INTRAOP_THREADS=1`, `TF_NUM_INTEROP_THREADS=1`, `OMP_NUM_THREADS=1`, GPU disabled, 12h cap per 1,000 episodes per model
   - Pilot first: 200 paired seeds to estimate discordance before freezing holdout (`1,000–4,269` pairs)
   - Promotion gate: `op='>='`, `min_delta=0.03`, **both** `duo-research` and Newcombe paired 95% CI lower bounds `> +3 pp`, and exact McNemar `p < 0.05`

## 5. Legacy DuoAI Module Classification
| Status | Modules |
|---|---|
| **Retain (Core RC1)** | `engine/duo_research_mcp.py`, `engine/dual_host15.py`, `engine/dual_worker15.py`, `engine/memory14.py`, `engine/shared_memory_mcp14.py`, `engine/research17.py`, `engine/orchestrator16.py` (watchdog/standby/routing), `engine/arena14.py`, `engine/evidence12.py`, `engine/research117.py`, `engine/routing.py`, `engine/worker17.py`, `engine/training18.py`, `engine/preflight17.py`, `engine/agent_protocol19.py`, `skills/{autonomous-research,research-hypothesis,ml-experiment-preflight}` |
| **Compatibility-only** | `engine/runtime19.py` (artifact/project helpers), `engine/peer181.py`, `engine/usage.py` |
| **Pending deprecation** | `engine/scheduler15.py`, `engine/dispatch17.py`, `engine/remote18.py`, `engine/orca14.py`, `engine/tool_runtime191.py` |
| **Safe to remove after migration validation** | Standalone web IDE frontend (`engine/ui19.js`, `engine/ui114.js`, `engine/ui114.css`, `Duo.py` embedded HTML shell) |

> Do NOT delete legacy history, `~/.duo/studio.sqlite`, or stop production `18747` until daily RC1 use is confirmed.

## 6. Host B (`rtx4060-worker`) Manual Recovery Steps
Tailscale shows Windows host `desktop-olm7j9b` (`100.101.135.72`) active, port 22 SSH unavailable, and WSL2 `rtx4060-worker` (`100.72.84.53`) offline >9h. On `desktop-olm7j9b` locally:
1. Open PowerShell / Windows Terminal and start WSL2: `wsl -d Ubuntu -- systemctl status ssh tailscaled` (start if stopped).
2. Confirm `tailscale status` shows `rtx4060-worker` online.
3. From Host A verify: `ssh -o BatchMode=yes rtx4060-worker "hostname; nvidia-smi --query-gpu=name,memory.free --format=csv,noheader"`.
4. Run Host B smoke & dual-host lock contention tests once reachable.

## 7. Known Limitations
- **Host B (`RTX 4060`) offline:** `REAL_HOST_B_GPU` and `REAL_DUAL_HOST_GPU` remain **`BLOCKED`**; Host A (`RTX 2060 SUPER`) operates independently.
- **No automatic `final_CC_2026` execution:** kept strictly read-only per project boundary until explicitly authorized.
- **Quota exhaustion:** tested via controlled fault injection (`adaptive_route()`); live subscription quotas were not deliberately exhausted.
- **Dual-host worker process:** `dual_worker15.py` remains intentionally separate from Orca's chat runtime so long-running training survives UI disconnects.
