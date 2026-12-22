# DuoAI v19.1 architecture consolidation

The branch starts from `e88280b`. The v19 audit, inventory, dependency map, consolidation plan, regression baseline, design principles, deployment guide and recorded execution receipts were checked against the actual entry points and data flow. The v19 recorded acceptance contains seven executor receipts, four training receipts and three discussions. v19.1 retains that evidence.

## Authority and dependency changes

| Surface | v19 | v19.1 |
| --- | --- | --- |
| Runtime ingress | Browser JSON, local CLI and existing scheduler | Same three transport families. Tools and migration are additional operations on the same surfaces. |
| Runtime state | `dispatch17` model execution | `dispatch17` owns model and tool execution, task controls, receipts and retries. |
| Legacy phase state | `agent9`, `studio`, `orch_queue`, `director18`, `peer181` | Original writers retained. A settled standalone dispatch can be adopted without copying its row. |
| Background scheduler | `scheduler15` with a configured timer | Same scheduler and schedule kind. No additional runtime daemon or database. |
| Host management | v16 telemetry, v17 leases and v18 worker receipt | Original boundaries retained. Host B can be offline. |
| Workspace | Projects, Conversation and Activity | Same three areas. Activity adds task controls, tool schema and verified artifact access. |

```mermaid
flowchart LR
    A[Browser or CLI] --> R[runtime19]
    S[scheduler15] --> Q[dispatch17]
    R --> Q
    Q --> M[Existing model adapters]
    Q --> T[Scoped tool adapters]
    Q --> E[(Existing SQLite events and task rows)]
    T --> E
    P[Original peer skill] --> Q
    P --> W[Existing host leases and trainer]
```

The stable task identity covers Submit and Plan. The existing SQLite writer atomically claims Dispatch. Execute records a model Session or tool receipt. Evaluate and Decide retain status and evidence in the event journal. Paused waiting work remains in the same row. An unknown active execution remains fenced by the existing expiry logic. Tool-only dispatch skips provider quota discovery.

## Verified entry-point count

Three operator transport families before and after, counted as the loopback browser API, the local CLI and the scheduler CLI. Production service and timer unit definitions were unchanged. The isolated preview uses one separate test service. Tool subprocesses are bounded children for the duration of a single task. The MCP worker additionally starts an isolated stdio process through its standard client. Legacy specialist CLIs remain compatibility entry points, so this count is specific to Unified Runtime ingress.

The tool engineering validation uses the existing one-CPU and 256 MiB offline container profile, plus the trusted local Git wrapper. Artifact and model probes do not acquire GPU. Native and CLI calls use an ephemeral worker with a scrubbed environment. The [acceptance report](V191_ACCEPTANCE.md) distinguishes recorded work from fixtures and deferred deployment.
