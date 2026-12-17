# v14 development — convergence and restart safety

Preserve the existing SQLite data and task directories. Development only:
no release zip, no deployment, no changes to Intersection or other research.
Use the existing authorities instead of adding another workflow service.

| Capability | Authority | Reuse / retirement boundary |
|---|---|---|
| Project and human task management | Odoo project.task | Duo keeps the execution reference; Odoo fields are a projection |
| Agent jobs and model scheduling | agent9 / agent118 / routing | One job queue; no separate Orca or Odoo model queue |
| Process evidence and experiment history | research117 / controller117 | Orca / Herdr are optional terminal transports, not acceptance authorities |
| Human research approval | acceptance117 | Odoo and Duo read the same ledger, not independent acceptance flags |
| Shared memory | memory14 / existing MCP bridge | Human-readable notes; no duplicate vector store |
| Tool registry and generated tools | tools14 / factory14 | Keep approval and sandbox boundaries; no eager optional third-party installs |
| Code intelligence | codebase14 | Optional adapter; do not build a second code graph |
| Git code delivery and remote CI observation | delivery120 / ci14 | Existing candidate proof remains necessary; no auto-merge/deploy |

The legacy research routes remain readable and available for historical tasks.
No evidence for safe removal of an existing route yet; retire only after a
migration test against real old data and equivalent functionality. Operator-only
local CLI commands are not model tools; do not automatically register privileged
approval, deployment or tool-publishing operations in the model catalogue.

## Completed this checkpoint
- GET job projects current manual approval from the authoritative ledger even
  when the job's cached status predates approval or revocation. Binding to topic,
  requirement, task and exact revision; independent formal proof stays separate.
- New operator approvals return a stable receipt on idempotent retries.
  Revoking and approving again creates a different receipt. Odoo retains a
  locally recorded approver only when the receipt is the same; approval made
  elsewhere does not invent an Odoo actor. Old approval rows still read without
  a receipt; historic local attribution is not asserted without a receipt.
- Finished Odoo jobs included in a bounded additional cron query, so approval
  changes propagate even after completion. Engine old-version responses without
  the approval field cannot authenticate an Odoo approval. Odoo module adds an
  internal receipt field (standard addon update required at eventual deployment).
  No direct PostgreSQL migration or Odoo deployment was performed.
- On runtime initialization, recover the persisted terminal execution result
  (including FAILED/BLOCKED/PAUSED) when the owner job was interrupted before
  committing it. Do not launch the already completed attempt again.
- A failed native supervisor spawn writes BLOCKED to the execution receipt, not
  a contradictory RUNNING marker. Retry may safely create a new attempt only
  when no program started.
- Failure counters are idempotent for a task/attempt using a small SQLite receipt
  table; existing historical counters remain untouched. Old recorded failures
  cannot be retrospectively deduplicated without old attempt receipts.

## Next gates
1. Live host integration: Odoo addon migration, cron, approval/revocation and ACL,
   real Orca/Herdr, shared memory via registered clients, tool invocation.
2. Real authenticated single-goal blank project, four-stage independent
   validation, actual scheduled run and LUNA notification. Existing offline fixture
   and local mock inference are not evidence of autonomous model capability.
3. Live Arena, GitHub CI/repair, restart under active GPU/Docker workload, backup
   and rollback test with a copy of actual existing research data. Unrecovered
   prior RC features require an explicit audit before release.

All implementation changes are intentionally small. No new dependency, daemon,
external model call or duplicate UI. Existing tool execution approval hashes
are unchanged. See CONVERGENCE_*_TESTS.txt for automated evidence.
