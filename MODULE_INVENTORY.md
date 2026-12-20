# Module inventory

Classification names describe consolidation intent. The listed compatibility surfaces stay present in this increment.

| Classification | Responsibility and evidence | Modules |
| --- | --- | --- |
| KEEP | Conversation/history and durable transcript | `chat114.py`, `chat_history.py`, `sync114.py`, `studio.py`, `personal130.py` |
| KEEP | Measured routing, usage and evidence | `routing.py`, `usage.py`, `arena14.py`, `outcome.py`, `evidence12.py`, `verify.py`, `progress115.py` |
| KEEP | Shared memory, clients and MCP compatibility | `memory14.py`, `memory_client_config14.py`, `memory_runtime14.py`, `memory_sync14.py`, `shared_memory14.py`, `shared_memory_cli14.py`, `shared_memory_mcp14.py` |
| KEEP | Training control, resource leases and acceptance | `research17.py`, `worker17.py`, `training18.py`, `remote18.py`, `soak18.py`, `preflight17.py`, `environment_manifest14.py` |
| KEEP | Core legacy execution and workspaces | `agent9.py`, `workspace11.py`, `delivery120.py`, `controller117.py`, `project116.py`, `execution11.py`, `runner9.py`, `lab.py`, `engine.py` |
| KEEP | Subject integrations with active compatibility contracts | `takeover12.py`, `intersection11.py`, `intersection12_eval.py`, `migrate117.py` |
| KEEP | Installation, GPU and benchmark utilities | `BuildProfile.py`, `DraftPR.py`, `InstallMath.py`, `SetupDocker.py`, `TestBoth.py`, `duo_gpu_check.py`, `arena_benchmark14.py` |
| MERGE | Recurring ingress on the existing timer | `scheduler15.py` |
| MERGE | Queue ingress with one dispatch authority | `dispatch17.py`, `research17ctl.py`, `duoctl.py` |
| REFACTOR | Workspace shell and origin-checked API | `Duo.py` |
| REFACTOR | Observation, legacy ownership and projects | `orchestrator16.py` |
| REFACTOR | Engineering workflow compatibility | `implementation113.py`, `agent118.py` |
| EXTRACT | Agent, execution transport and CLI output adapters | `accounts.py`, `stream.py`, `adapters17.py`, `herdr14.py`, `orca14.py`, `native14.py` |
| EXTRACT | Existing skill candidates with distinct APIs | `ci14.py`, `codebase14.py`, `collection14.py`, `factory14.py`, `tools14.py`, `vision15.py`, `web_watch15.py`, `zip91.py` |
| EXTRACT | Research planning, paired experiments and peer skill | `research.py`, `research11.py`, `research117.py`, `design18.py`, `director18.py`, `peer181.py` |
| KEEP | v19 runtime entry, role protocol and typed skill registry | `runtime19.py`, `agent_protocol19.py`, `skills19.py`, `ui19.js` |
| KEEP | Browser legacy tabs and shared client compatibility | `ui114.js`, `ui114.css` |
| KEEP | Separate integration surfaces, cron and bridge | `addons/duo_workbench`, `integrations`, `compose.yaml` |
| KEEP | Training images and reproducible acceptance fixtures | `engine/Dockerfile.*`, `acceptance`, `evals`, `tests`, `engine/test_*.py` |
| KEEP | CLI runner example fixture | `engine/example9/run.py` |
| DEPRECATE | No entry point meets the deployment and caller-evidence threshold in this increment | None |
| DELETE | No dependency-proven safe deletion in this increment | None |

Runtime imports and active entry point tracing are catalogued in [the dependency map](DEPENDENCY_MAP.md).
