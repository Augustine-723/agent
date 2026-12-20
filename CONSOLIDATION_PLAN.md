# Incremental consolidation plan

## Milestone delivered by v19

- Natural-language ingress and scope controls use the same `dispatch17` task ledger that drives peer research. Runtime19 payloads carry one typed skill and role, a bounded goal, the prior executor and current project memory.
- Codex and agy are interchangeable CLI routes within authorized project policy. The Claude route uses the existing agy transport with an explicit Claude model selection. The model adapter accepts the same data and produces the same structured receipt.
- The paired-research skill keeps the proved v18.1 discussion, receipt and training paths. Deterministic paired-score ranking compares candidates only with the expected four seed pairs and checked measurements.
- Projects, Conversation and Activity are the primary Workspace areas. Legacy discussions, host telemetry, tools and quota remain available on demand.
- The existing scheduler can drive the Runtime through an opt-in schedule. There is no new required daemon or secondary controller.

## Data migration

Existing rows remain readable in place. Activating Runtime for a new project creates an explicit policy in `orch_projects.config`. Task metadata is versioned in `dispatch17.context`. Legacy rows without metadata follow existing behavior. A workspace view reads status, approvals, Session, output and retries from the canonical row and reads research phases separately. The legacy queues have no automatic import or mirror write. Old owners, task IDs, checkpoints and credentials stay untouched.

For deployment on a real database, take and verify an SQLite backup, record the installed revision and enabled schedules, and rehearse the candidate code against an approved copied state. Keep project enrollment explicit. Before enabling a Runtime schedule, audit ownership, active leases, approval mode and supported providers. To roll back, disable the new schedule, let in-flight CLI or training leases settle, preserve the newer journal, and revert source to `e6cef59`. Additive JSON keys can remain in place. If rolling back with new queued rows, cancel or park them first because the older code cannot enforce v19 role and skill behavior.

## Deferred decisions

- Move additional legacy execution families onto the canonical queue after documenting their state, artifacts and replay contracts. Existing active jobs stay with their owning driver until an approved migration is available.
- Broaden the reviewed Skill plug-in contract using existing `tools14`, `execution11` and stdio memory MCP. Current model outputs are data, and the Runtime does not accept ad hoc shell recipes or install Skills from those outputs.
- Turn Arena evidence into per-task advisory route scoring once enough comparable samples exist. Current dispatch ranks by role, prior executor, provider availability and inherited manual controls, with per-project task and time budgets.
- Use reviewer and test evidence to propose future Skill or Runtime changes. Production self-modification requires a separate review and authorization contract.
- Verify live physical dual-host GPU execution when both worker and external owners make capacity available. The isolated CPU pilot and logical offline rehearsal provide separate evidence.
