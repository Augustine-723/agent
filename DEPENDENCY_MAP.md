# Dependency map

## Execution boundaries

```mermaid
flowchart LR
  UI[Workspace and original topics] --> API[Duo API]
  API --> DB[(SQLite)]
  API --> D[Canonical dispatch17]
  Timer[scheduler15] --> D
  Timer --> P[peer181 research skill]
  P --> D
  P --> C[chat114 and accounts]
  P --> T[director18 and research17 leases]
  T --> W[Training adapter: tmux, Docker, SSH]
  D --> A[Provider CLI adapters]
  D --> DB
  C --> DB
  T --> DB
```

Static imports include local imports inside functions. Entry points across HTTP, subprocess, tmux, SSH, the Odoo bridge and the systemd timer also require operational tracing.

| Engine module | Statically referenced engine modules |
| --- | --- |
| `BuildProfile.py` | `lab` |
| `DraftPR.py` | Independent within engine |
| `Duo.py` | `accounts`, `agent9`, `chat114`, `chat_history`, `engine`, `lab`, `memory_runtime14`, `migrate117`, `orchestrator16`, `personal130`, `research`, `runtime19`, `scheduler15`, `studio`, `sync114`, `takeover12`, `usage`, `workspace11`, `zip91` |
| `InstallMath.py` | Independent within engine |
| `SetupDocker.py` | `lab` |
| `TestBoth.py` | `accounts` |
| `accounts.py` | `stream` |
| `adapters17.py` | `orchestrator16`, `research117`, `research17` |
| `agent118.py` | `arena14`, `chat_history`, `research117`, `studio` |
| `agent9.py` | `accounts`, `agent118`, `arena14`, `chat_history`, `ci14`, `codebase14`, `collection14`, `controller117`, `delivery120`, `evidence12`, `execution11`, `herdr14`, `implementation113`, `memory_runtime14`, `native14`, `outcome`, `personal130`, `progress115`, `project116`, `research11`, `research117`, `routing`, `runner9`, `studio`, `sync114`, `takeover12`, `tools14`, `usage`, `zip91` |
| `agent_protocol19.py` | Independent within engine |
| `arena14.py` | `routing` |
| `arena_benchmark14.py` | `accounts`, `studio` |
| `chat114.py` | `accounts`, `chat_history`, `orchestrator16`, `personal130`, `routing`, `studio`, `sync114`, `workspace11` |
| `chat_history.py` | `memory14`, `studio`, `sync114` |
| `ci14.py` | `agent9`, `controller117`, `delivery120`, `research117`, `studio`, `workspace11` |
| `codebase14.py` | `research117`, `studio`, `workspace11` |
| `collection14.py` | `agent118`, `agent9`, `controller117`, `project116`, `research117`, `studio`, `sync114`, `tools14` |
| `controller117.py` | `agent118`, `agent9`, `arena14`, `ci14`, `collection14`, `execution11`, `factory14`, `implementation113`, `progress115`, `project116`, `research11`, `research117`, `routing`, `studio`, `takeover12`, `tools14` |
| `delivery120.py` | `research117`, `studio`, `workspace11` |
| `design18.py` | Independent within engine |
| `director18.py` | `dispatch17`, `orchestrator16`, `preflight17`, `remote18`, `research17`, `scheduler15`, `studio`, `training18`, `worker17` |
| `dispatch17.py` | `agent_protocol19`, `orchestrator16`, `research117`, `research17`, `studio` |
| `duo_gpu_check.py` | `execution11` |
| `duoctl.py` | `accounts`, `ci14`, `codebase14`, `factory14`, `orchestrator16`, `scheduler15`, `studio`, `tools14` |
| `engine.py` | Independent within engine |
| `environment_manifest14.py` | Independent within engine |
| `evidence12.py` | `workspace11` |
| `run.py` | Independent within engine |
| `execution11.py` | `lab`, `workspace11` |
| `factory14.py` | `execution11`, `research117`, `tools14` |
| `herdr14.py` | `accounts`, `execution11`, `native14`, `orca14`, `research117` |
| `implementation113.py` | `workspace11` |
| `intersection11.py` | Independent within engine |
| `intersection12_eval.py` | Independent within engine |
| `lab.py` | Independent within engine |
| `memory14.py` | `engine`, `sync114` |
| `memory_client_config14.py` | `shared_memory14` |
| `memory_runtime14.py` | `memory_sync14`, `shared_memory14` |
| `memory_sync14.py` | `shared_memory14`, `shared_memory_cli14` |
| `migrate117.py` | `agent9`, `controller117`, `research117`, `studio` |
| `native14.py` | `accounts`, `agent9`, `implementation113`, `research117`, `workspace11` |
| `orca14.py` | Independent within engine |
| `orchestrator16.py` | `accounts`, `director18`, `dispatch17`, `peer181`, `personal130`, `research17`, `routing`, `scheduler15`, `studio`, `usage` |
| `outcome.py` | Independent within engine |
| `peer181.py` | `agent_protocol19`, `chat114`, `chat_history`, `director18`, `dispatch17`, `orchestrator16`, `personal130`, `research117`, `research17`, `scheduler15`, `skills19`, `studio`, `sync114` |
| `personal130.py` | `agent9`, `memory14`, `memory_runtime14`, `research117`, `shared_memory14`, `studio`, `sync114` |
| `preflight17.py` | Independent within engine |
| `progress115.py` | Independent within engine |
| `project116.py` | `progress115` |
| `remote18.py` | `execution11`, `training18` |
| `research.py` | `lab` |
| `research11.py` | `agent9`, `execution11`, `implementation113`, `progress115`, `studio`, `takeover12`, `workspace11` |
| `research117.py` | `delivery120`, `execution11`, `factory14`, `herdr14`, `research11`, `studio`, `tools14`, `workspace11` |
| `research17.py` | `orchestrator16`, `preflight17`, `research117`, `studio` |
| `research17ctl.py` | `adapters17`, `dispatch17`, `orchestrator16`, `preflight17`, `research17`, `scheduler15`, `studio`, `worker17` |
| `routing.py` | `usage` |
| `runner9.py` | `lab`, `zip91` |
| `runtime19.py` | `agent_protocol19`, `dispatch17`, `memory14`, `orchestrator16`, `peer181`, `research117`, `research17`, `scheduler15`, `skills19`, `studio`, `sync114` |
| `scheduler15.py` | `ci14`, `collection14`, `director18`, `dispatch17`, `orchestrator16`, `peer181`, `personal130`, `research117`, `research17`, `runtime19`, `studio`, `usage`, `web_watch15` |
| `shared_memory14.py` | `memory14` |
| `shared_memory_cli14.py` | `shared_memory14` |
| `shared_memory_mcp14.py` | `memory_sync14`, `shared_memory14` |
| `skills19.py` | Independent within engine |
| `soak18.py` | `director18`, `research17`, `studio`, `training18` |
| `stream.py` | `accounts` |
| `studio.py` | `accounts`, `research`, `routing` |
| `sync114.py` | `agent9`, `studio`, `workspace11` |
| `takeover12.py` | `agent9`, `evidence12`, `execution11`, `progress115`, `project116`, `research11`, `studio`, `workspace11` |
| `tools14.py` | `factory14`, `sync114` |
| `training18.py` | `execution11` |
| `usage.py` | `accounts` |
| `verify.py` | `lab` |
| `vision15.py` | `usage` |
| `web_watch15.py` | `research117`, `studio`, `vision15` |
| `worker17.py` | Independent within engine |
| `workspace11.py` | `studio` |
| `zip91.py` | `agent9`, `research`, `studio` |

## Dynamic and external surfaces

- Browser tabs POST to `Duo.Handler`. Its origin gate applies before dispatch into account, studio, chat, workspace or Runtime handlers.
- The `duo-scheduler.timer` invokes the scheduler CLI. The Runtime is another opted-in schedule kind.
- `peer181` binds persistent task, chat and training IDs. The complete proven path is in [the architecture audit](ARCHITECTURE_AUDIT_V19.md).
- The `shared_memory_mcp14` stdio server exposes project-scoped memory operations. Workspace tools may also use trusted recipes and offline execution independently.
- The Odoo controllers consume the existing loopback API through their bridge. Luna consumes notices through its CLI. The desktop wrapper starts an independent existing browser entry point.
- Device and terminal providers use operating-system process boundaries and provisioned tool access. Availability, login and image requirements cannot be verified by AST analysis.
