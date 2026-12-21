# Duo Memory Isolation — Migration & Rollback Guide

## 1. Read-Only Legacy Namespace Audit
Run the new non-mutating audit command against any existing vault:
```bash
PYTHONPATH=/home/augustine/orca-memory-isolation/engine \
  /home/augustine/DuoAI-dev/.venv/bin/python \
  /home/augustine/orca-memory-isolation/engine/shared_memory_cli14.py \
  --vault ~/Duo-Memory audit
```
Reports 4 issue classes without modifying any file or inferring ownership from content:
- `cross_project_parent_links`
- `orphaned_handoffs`
- `ambiguous_ownership`
- `invalid_bindings`

## 2. Backup Before Activation
```bash
TS=$(date +%Y%m%d-%H%M%S)
mkdir -p ~/duo-backups/memory-isolation-$TS
cp -a ~/.config/orca/mcp-servers/.orca/bot-tools.json ~/duo-backups/memory-isolation-$TS/
[ -d ~/Duo-Memory ] && cp -a ~/Duo-Memory ~/duo-backups/memory-isolation-$TS/Duo-Memory
```

## 3. Migration Policy
- **Do NOT auto-migrate or reassign** legacy shared records (`duo-orca-research`, `acceptance-test`).
- Preserve existing entries read-only under their original namespace for auditability.
- Quarantine ambiguous records logically rather than deleting or overwriting them.
- New projects must use dedicated per-project MCP instances (`--project <project-id>`).

## 4. Production Activation (Requires Explicit User Authorization)
1. Merge `fix/orca-memory-project-isolation` into `release/orca-research-rc1` (after reviewing `MODEL_REVIEW_AND_EVIDENCE.md`).
2. Replace the single shared `duo-memory` entry in `~/.config/orca/mcp-servers/.orca/bot-tools.json` with dedicated project-bound entries (e.g., `duo-memory-wuwa`, `duo-memory-final-cc`), setting each entry's `workspaces` scope where applicable.
3. Verify with `orca-ide mcp list`.

## 5. Rollback Procedure
```bash
cp -a ~/duo-backups/memory-isolation-<TS>/bot-tools.json ~/.config/orca/mcp-servers/.orca/bot-tools.json
[ -d ~/duo-backups/memory-isolation-<TS>/Duo-Memory ] && \
  rm -rf ~/Duo-Memory && cp -a ~/duo-backups/memory-isolation-<TS>/Duo-Memory ~/Duo-Memory
orca-ide mcp list
```
