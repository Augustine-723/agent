# Safe pruning report

| Decision | Modules or paths | Evidence and retirement condition |
| --- | --- | --- |
| KEEP | `dispatch17`, `research17`, `scheduler15`, `chat114`, `tools14`, `execution11` | Still on the observed live path. Existing queue, tool authorization, review transcripts, locks and operator schedules have active callers. |
| MERGE | Runtime task actions and tool execution | One existing ledger and scheduler claim path now handle submit, approval, pause, resume, cancellation, receipt and result. The tool adapter holds no task state. |
| EXTRACT | Native tool, CLI, approved HTTPS, local MCP and custom script adapters | `tool_runtime191` defines one schema and receipt envelope while calling the existing boundaries. |
| KEEP | Distinct model routing and quota layers | `routing` and `usage` remain provider authorities. Runtime role selection augments dispatch within its policy. The discussion engine still handles reviewer selection independently. |
| KEEP | Legacy `agent9`, `studio`, `orchestrator16`, `director18` and `peer181` | HTTP, cli, timer, persisted work and evidence call paths still resolve here. Their states are not interchangeable with dispatch receipts. |
| KEEP | Standalone Watchdog and worker-health jobs | The legacy Watchdog tracks observations and expected external results. Worker health judges ownership, heartbeat age and leases. Combining them before preserving those semantics would misclassify idle and offline hosts. |
| DEPRECATE | None in this increment | Check deployed callers, active queues and data-copy compatibility before deprecation. |
| DELETE | None | Neither the runtime traces nor the copied SQLite proof establish a whole legacy module as unused. |

The browser keeps its original specialist workbench as a compatibility surface. Runtime becomes the preferred isolated workflow for new scoped tasks. Retirement requires equivalent controls and an independently verified way to recover outstanding records after switching.
