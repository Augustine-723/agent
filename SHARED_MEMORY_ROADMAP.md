# v14 Shared Memory development checkpoint (RC4 recovery branch)

Decisions 1A–5A: Markdown/private Git; automatic progress, human approval for durable
preferences and major decisions; begin/resume and milestone handoff; Duo UI plus
optional Obsidian; local clones with reconciliation after Ubuntu outage.

## Responsibility boundaries
- Odoo: projects, tasks and approvals. Duo: execution, validation, scheduling.
- Orca: target operator frontend; codebase-memory-mcp: code index, not user memory.
- Shared Memory MCP: one project-scoped stdio server per workspace. Same vault on
  a device, private Git clones between devices. No remote MCP HTTP in this checkpoint.
- Markdown is authoritative for the new vault; old SQLite notes are untouched.
  Import is explicit, read-only toward the database, repeat-safe for sequential imports.
  Legacy UI and optional context bridge continue to work during migration.
- Raw artifacts, OAuth, tokens, secrets and databases do not belong in the vault.
  Use references to execution evidence; agent statements are not proof.

## Development sequence
| Stage | Deliverable | Status |
| --- | --- | --- |
| M1 | Markdown vault, six MCP tools, proposal/review, offline handoff divergence detection | Implemented, targeted tests |
| M2 | Opt-in read bridge, read-only SQLite import preview and repeat-safe proposal import, explicit non-force Git sync | Implemented, targeted tests |
| M3 | Per-client config, bounded MCP results, opt-in auto Git sync, true provider tests | Partial; live clients pending |
| M4 | Scheduler gate, Duo status, Odoo bridge, Orca UI and independent approval | Partial; gate/bridge done |
| M5 | Environment manifests, pinned Python Docker blueprint, dependency locking | Partial; live build pending |
| M6 | Reconstruct missing RC5–RC9.5 and integrate, then v14 full end-to-end acceptance | Regression complete; live validation blocked |

No release package or deployment until v14 complete. No existing research data changed.
This branch is relative to the available RC4 archive; not a recovered RC9.5.

## Tool behavior
MCP tools are named memory_search, memory_read, memory_save, memory_handoff,
memory_resume, memory_status. They use one fixed project ID from startup
configuration. Global personal notes are readable and only proposals can be
written globally through MCP. Major project changes may be proposed, not approved.
For handoff, provide the exact current head reference(s) from resume. Concurrent
offline writes become parallel heads; the system reports NEEDS_USER until a
human explicitly reconciles them. A changed historical handoff hash is flagged.
Review CLI is intended for the operator only; it is not an OS authorization
boundary if the same AI can invoke arbitrary shell/file operations. Enforce an
independent approval identity / ACL before production. Semantic detection of
contradictory natural-language claims remains pending; use stable decision keys.

## Local development (not deployment)
In a Python environment with the tested MCP package (requirements-memory14.txt),
from engine:
    python -m unittest -v test_shared_memory14 test_memory14

Example client command: python /absolute/path/engine/shared_memory_mcp14.py
with args --vault /absolute/path/Duo-Memory --project <existing-topic-id>.
Use that command in per-project MCP stdio config for three providers. The server
does not require a provider API key. Real Claude/Codex/Antigravity setup and
automatic session hooks remain production acceptance work.

Optional environment DUO_MEMORY_ROOT lets existing Duo prompts retrieve bounded
shared memory alongside legacy context. It is off by default. The bridge warns
if user decisions are pending; it does not yet enforce the existing scheduler's
execution gate. Never use the prompt warning as a substitute for that gate.

The vault is readable with Markdown editors. Project directories use a readable
ID plus deterministic hash to prevent collisions in case-insensitive filesystems.
Manual files PROFILE.md, PREFERENCES.md, PRINCIPLES.md and DECISIONS.md are readable.
Entries have a compact Markdown comment for identifiers and ancestry.
Do not edit immutable entries after sharing; append a correction or review.
Review / reconcile with shared_memory_cli14.py in a trusted operator terminal.
Legacy-preview reads studio.sqlite in read-only mode; legacy-import requests
confirmation and adds proposals without editing the original database. Review any
imported proposal before treating it as approved.

Git sync is explicit, for a dedicated private vault repository with prior user-
reviewed commits, configured remote and existing tracking branch. The command
merges instead of force pushing, preserves Git conflicts for human resolution,
and refuses dirty worktrees. Local data is still available when the central
machine is off; transfer is only available for already synchronized revisions.
Automated commits/sync and SSH credential provisioning are not implemented yet.

## Acceptance
- Same project handoff visible from independent MCP processes; other projects isolated.
- Hand-off forks from independent offline clones preserved after Git merge; explicit resolution.
- Personal and major decisions require proposals/approval, same-key contradictions
  and stale edits flagged; preserve source database.
- Real provider-specific clients, automatic start/milestone hooks, security isolation,
  cloud private repo, Windows/Linux parity, central Odoo approval and Discord notification
  must be tested on target hosts before claiming production completion.

## M3–M6 follow-up (integration development checkpoint)
- M3: Generated stdio config for Codex, Claude Code and Antigravity with
  workspace instructions; optional auto-sync on MCP resume/save/handoff.
  Dedicated vault repository only. Auto-commit permits exclusively new validated
  progress/handoff/proposal Markdown files; rejects tracked changes, arbitrary
  untracked files and approval receipts. Explicit user opt-in is required
  (--auto-sync for MCP or DUO_MEMORY_AUTOSYNC=1 for Duo's independent background
  sync loop). Network failure preserves local commits. Git conflicts need human
  resolution; no force push. Exact-entry reads and paged summaries available.
  Installing provider-specific hooks and live sessions is still pending.
- M4: Opt-in Duo scheduler gate for new model decisions. Existing execution
  supervisor keeps running/polling; no second scheduler. Terminal task
  transitions save idempotent progress notes, with evidence task IDs and clear
  labeling. Existing Odoo bridge and LUNA blocked-event machinery reused.
  Duo memory panel and duoctl memory-status expose whether memory is enabled
  and whether confirmation is required. Full shared-note editing UI and isolated
  Odoo human approval endpoint/Orca frontend integration remain pending.
- M5: Read-only environment inventory (explicit Python interpreter/package
  versions, host CLI presence, GPU driver if available, dependency file hashes).
  Optional Dockerfile candidate requires a base image digest and strict
  hash-locked requirements.lock. No automatic dependency installation,
  no arbitrary project files or secrets copied. Only Python blueprint supported;
  actual container build, hardware/license compatibility and lock generation
  need target host or project-specific tooling.
- M6: Engine and Odoo-bridge regression on recovered RC4 + new memory work.
  No actual Claude/Antigravity/Codex model calls, private GitHub sync, Odoo
  server, Orca, Docker or GPU test on this executor. Existing RC5–RC9.5 source
  not available; this is not full v14. Before release: recover/reconstruct prior
  roadmap (codebase-memory MCP, Arena, Orca and others), enforce independent
  approval credentials, configure and exercise three genuine provider clients,
  validate Windows/Ubuntu offline cross-device sync, perform live Odoo and
  container tests, prove empty-project autonomous build with real model and
  preserve actual artifacts. Continue without deployment or packaging.

### Development operations (not deployment)
- Print per-project configuration candidate:
  python engine/memory_client_config14.py --vault /path/to/vault --project topic-id
- Run explicit read-only project environment inventory:
  python engine/environment_manifest14.py /path/to/project --python /path/to/python
- Read current Duo memory status through existing loopback API:
  python engine/duoctl.py memory-status topic-id
- Auto-sync is off by default; use independent private vault repo and user-reviewed
  initial commit/remote, then opt in. Manually reviewed tracked Markdown changes
  and decision approvals must be committed by operator before automatic sync.
  Generated config doesn't overwrite user settings or force provider hook installation.

## Live Ubuntu acceptance (2026-12-17)
- Operator terminal evidence: Codex created a handoff; Gemini Hydrogen Low read its
  reference and created a successor; Codex read the successor with only
  memory_resume enabled. Vault reported two entries, one head, no missing
  parents, pending decisions, conflicts or integrity issues.
- Treat the model's claimed completion as separate from the actual read/write
  evidence. Provider permissions were granted to individual test tools only.
- Config generation preserves the virtualenv executable path (including symlinks)
  and supplies scoped optional approval candidates. With auto-sync enabled,
  operations that may synchronize remotely are not auto-approved by the candidate.
- Adaptive Gemini/Claude routes consult the current local agy catalogue. An
  unavailable configured model can be substituted only within the same provider
  and effort tier; the actual model and requested ID are recorded. If catalogue
  discovery itself fails, existing CLI behavior is retained, not interpreted as
  proof that a model is available. Manual model selection is unchanged.
- Both streaming and non-streaming Antigravity responses reject denied actions
  even when the transport reports SUCCESS.
- Still pending: private remote Git and cross-device acceptance, real Claude
  session, live Odoo, independently enforced production approval boundary, and
  final integrated release validation. No production deployment or data migration.
