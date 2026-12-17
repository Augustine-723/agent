# Duo v14 development — Orca transport and cross-interface acceptance
Base d485156. Development only. No release/deployment. Do not change original research data.

## Orca reuse
Use the documented upstream terminal create command (https://github.com/stablyai/orca/blob/main/docs/site/content/docs/cli/reference.mdx).
Duo stays the only scheduler, model router, approval authority and evidence journal.
Orca is an optional local terminal surface (Ubuntu central host), not a second
agent/job system. Herdr and direct local execution remain supported.
For future host acceptance, operator first installs the actual Orca IDE CLI
(on Linux orca-ide, not the GNOME screen reader) and registers a dedicated empty
local folder workspace in Orca. Set DUO_RUNTIME=orca and DUO_ORCA_WORKSPACE
to its absolute path. No automatic app/server start, installation, pairing,
creation/deletion of branches or workspaces. Explicit local host and persisted
workspace selector, no inherited ORCA routing environment. Never send raw
model/user command strings to terminal creation: worker command contains
only quoted fixed paths. Same existing request/launch/worker claims and receipts.
Old pending requests preserve Herdr; new Orca requests preserve Orca on restart.
Ambiguous launch remains blocked after timeout; never fallback-launch automatically.
The original task/outside-project data are still owned by Duo. Terminal title and
handle are not proof of program success. Model result and supervisor evidence
are mandatory. The adapter is tested using a fake CLI launching a real benign
subprocess; the actual Orca runtime/CLI and remote GUI have not been tested.
Before making Orca the default, verify live startup, restart, session persistence,
permissions, model login and evidence against the installed actual version.
Orca native editor/worktree/browser/terminal/automation are reuse targets rather
than new Duo implementations; existing UI and Herdr remain as migration fallback.
Do not run Orca's automatic workflows and Duo's scheduler for the same goal.

## Odoo
Current job bridge routes work to the same single engine. New manual refresh of
status/evidence including completed jobs; stale displayed approval cleared when
the returned accepted revision is no longer the same. Acceptable revision is
only projected when job done AND task accepted with matching proof. Existing
engine confirm-proof still verifies candidate/artifact hashes; no automatic
merge/PR/push/deploy. Revocation from other interfaces for the same revision
still needs future synchronization. No Odoo runtime here, XML/import and HTTP
projection tests are not real database installation/ACL tests.

## Blank four-stage test
acceptance/live_four_step.py --live --provider o --model <authorized model ID>
--output <new isolated directory> (live flag deliberately explicit).
Reuses existing live benchmark and independent Docker supervisor. No templates
prewritten in candidate workspace, just public input JSON. Separate processes
with persistent JSON history; hidden matched test sequence covers initial fetch,
same-slot repeat with changed input, reordered unchanged data, changed data,
empty data; validates exact reports, snapshots, notifications, retrieval across
slots, immutable source/input. Every process logs exit, duration and actual argv.
A missing Docker/CLI, no completed candidate, rejected independent test or
incomplete execution is not a pass. This tests offline collection input,
last-seen memory, scheduler slot idempotency, local outbox and retrieval contract.
Actual HTTPS, system timer, LUNA delivery and semantic RAG remain separate
host gates. No live model calls were made in this environment.

## Pending gates
- Real Orca/Odoo/GPU/Codebase Memory integrations, Odoo ACL/per-project isolation.
- Full single-goal four-stage task on real authenticated model and Docker;
  live HTTPS/timer/Discord/RAG end-to-end remains pending.
- CI external check and explicit human review workflow, no automatic deploy.
- Live model Arena, semantic knowledge retrieval, remaining recovered RC roadmap.
- No old research data was modified; no v14 packaging or release.

Convergence follow-up: same-revision approval/revocation projection implemented
in CONVERGENCE_ROADMAP.md; still requires live Odoo validation.
