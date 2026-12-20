# Architecture audit for DuoAI v19

The audit starts at `develop/v18.1` revision `e6cef59`. It covers tracked engine modules, integration entry points, runtime imports, database ownership, the browser and the persisted Sandbox evidence. The repository also contains a full Odoo workbench add-on, independent integration adapters and experimental acceptance utilities.

## Existing authority boundaries

| Surface | Current authority | v19 treatment |
| --- | --- | --- |
| Project ownership and policy | `orch_projects` and `orch_locks` | Reuse existing managed ownership gate. Explicitly exclude Intersection. |
| Model dispatch and artifacts | `dispatch17` and `research17_events` | Authority for new Runtime task state, approvals, result, attempts and Session |
| Peer research phase | `peer181` and `peer181_completion` | Skill phase and evidence. Refers to dispatch identity and training receipt. |
| Training resource ownership | `research17_hosts`, `research17_tasks`, v16 GPU lock | Preserve atomic resource leases and checkpoint reconciliation. |
| Original direct engineering and experiment history | `agent9`, `records`, `orch_queue`, `director18` | Preserve established drivers and original IDs during migration. |
| Collaboration | `topics114`, `chat114` and browser topic state | Retain original manual discussion and transcript. |
| Memory | `duo_memory14`, import history, configured shared vault | Read project-scoped retrieval. Global memory requires project opt-in. |
| Recurrence | `schedules15`, `schedule_runs15` and scheduler timer | Add one opt-in job type to this scheduler. |

SQLite remains the controller's source of durable state. The Runtime uses the existing writer transaction for task and evidence transitions. Its JSON metadata occupies the existing dispatch context. The first consolidation adds no table, replacement queue, migration daemon or separate persistence service.

## Actual v18.1 call chain

1. `peer181.step` compiles an allowlisted trial and inserts a task through `dispatch17.insert`.
2. `dispatch17.tick → _take → execute_cli → _execute_cli → parse_result → _finish` claims the task, launches a fresh agy process, validates its structured result and commits the Session and outcome.
3. `peer181.advance_trial → trial → director18.stage/launch/watch` stages a worktree, obtains a `research17` lease and launches `training18` in an isolated Docker worker through tmux.
4. The controller evaluates held-out pairs, checks the receipt hash, and writes the completion manifest through `peer181.ingest`. It separately records the evidence package and latest measured best.
5. `peer181.discussion → chat114.submit → tick → discuss → peer_protocol → ask → accounts.invoke` saves five real model turns. `sync114.append` preserves the original user-visible topic transcript. The final answer is validated against the plan allowlist.
6. `peer181.step` advances consensus to a deterministic prompt and dispatches the next task. The existing project, wall-time and round budgets determine when to stop.

The v18.1 acceptance JSON contains four completed agy runs, three GPT/Gemini discussions, artifact Git revisions, Session IDs, paired scores and event fingerprints. This is stronger evidence of the live path than an import reference by itself.

## Integration and services

`Duo.py` serves the browser and JSON API. It initializes local SQLite and starts the existing chat, legacy Agent, studio and memory workers. `duoctl`, `research17ctl`, `director18` and `peer181` have independent operator entry points. `scheduler15` manages recurrence invoked by the existing user timer. The deployable Odoo add-on, Luna timer, desktop wrapper, stdio memory MCP server, Docker profiles and remote SSH worker all retain their independent compatibility surfaces.

The audit observed the production controller and timer plus independent v18 and v18.1 test services. v19 validation uses its own marked state root and loopback port. Host B is an on-demand WSL worker. Access to an SSH alias does not confer authority to move or stop an external run.

## Decision

The evidence supports consolidating ingress and the browser around the existing queue first. It does not support deleting legacy modules by version or file size. The migration plan preserves all existing task types and identifies the proofs required before any future retirement.
