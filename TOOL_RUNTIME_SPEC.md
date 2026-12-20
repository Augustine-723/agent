# Tool Runtime specification

Tool identifiers are qualified with their adapter family. The Runtime catalogue exposes exact object schemas, adapter family and a maximum timeout. The caller supplies a project-scoped request ID. Retries with the same identity and payload reuse the canonical task. A different payload with that identity is rejected.

| Tool | Transport | Authorized effect |
| --- | --- | --- |
| `native.json-summary` | Existing native recipe executor | Summarize a bounded JSON list or object in a task-local directory |
| `cli.git-version` | Existing controlled Git adapter | Execute one fixed CLI query |
| `mcp.memory-status` | MCP stdio discovery and call | Inspect memory status in a fresh isolated vault bound to the worker |
| `api.approved-recipe` | Existing fixed HTTPS adapter | Run a separately project-approved recipe through the original URL and output checks |
| `script.verify-limiter` | Existing offline Docker and Git wrappers | Evaluate the project-local Codex source against a fixed non-ML test contract and record a Git revision |

Only a trusted local operator can grant a project capability using `runtime19.py grant-tool`. HTTP submits enrolled capabilities and cannot grant them. Claim and execution both recheck the project policy. The fixed HTTPS adapter also checks the separate recipe approval. No model output becomes a command, authorization grant, recipe URL or MCP server URL. Codex structured tasks on the new profile disable the shell tool and hooks, ignore user config and keep the existing read-only CLI sandbox. The engineering worker takes only a same-project completed candidate from that profile. agy and Claude retain their established provider sandbox and remain separately constrained to structured outputs. This version does not claim that the latter CLI removes every discoverable provider-side tool.

The worker has an attempt-owned directory and a minimal environment. Fixed adapters produce a typed receipt and referenced artifacts. The verifier compares declared bytes and SHA-256 before the artifact API returns bounded UTF-8 evidence. Tool runner failures, validation and authorization failures, deadlines, quota and resource deferrals, and cancellation persist as separate diagnostic reasons. Active cancellation marks the original row while keeping its claim fenced until the supervisor finishes. Waiting work can pause and resume using the same identity. The existing host agent's shell, local filesystem and Git configuration are outside candidate code execution.

A dedicated tool worker is a bounded child, with no persistent worker. MCP uses the existing stdio server and SDK. The JSON and HTTPS tools use `tools14`. Git and Docker use existing wrappers. The custom script is a shipped verifier with tests fixed by the controller.
