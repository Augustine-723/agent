# DuoAI Research OS v17.5

DuoAI v17.5 adds worker coordination and authorized research-agent dispatch to the v16 monitor. The existing five modes, GPT/Gemini/Claude routing, and v16 research records remain available through their original entry points.

## Runtime architecture

```mermaid
flowchart LR
    O[External read-only observation] --> V[v16 Watchdog]
    W[Trusted worker telemetry and lease reports] --> C[v17 Worker coordinator]
    S[scheduler15] --> V
    S --> C
    S --> D[v17.5 Agent dispatcher]
    C --> E[(SQLite event journal)]
    E --> D
    D --> A[Fresh Codex or agy CLI process]
    A --> D
    D --> E
    E --> M[Existing Monitor mode]
```

The worker coordinator persists host state, tasks, leases, retry counters and events in additive tables in `studio.sqlite`. A worker announces resources with `heartbeat`, polls `claim`, then sends lease-bound `report` updates. `sample` reads available CPU capacity, RAM, disk and NVIDIA GPU information. GPU assignment requires visible headroom and no observed foreign GPU process or utilization. An unavailable GPU process probe removes GPUs from the sample. NVIDIA device UUIDs are used for worker GPU identity.

Task admission, dependency checks, resource reservations, and the shared v16/v17 GPU lock use one SQLite writer transaction. The shared lock conservatively permits one GPU lease per host. CPU, memory and disk budgets are reserved across the active leases. Worker loss preserves leases and checkpoints. A fresh session fences the old session and must reconcile through `pending` and `report`. Workers should use `checkpoint` to verify a saved file inside their scratch directory against its expected checksum. The coordinator trusts the worker's checkpoint and stopped-process attestation. The worker decides how to start or recover its own process from the lease. No remote command runner is installed by this branch.

External records support reporting progress, results and contextual handover offers. Only trusted local operators can submit commands. These records carry declared Agent ownership. They provide no independent identity verification for remote callers. Handover requires a managed project and a matching approval recorded by the operator. Intersection is hard-blocked from v17.5 dispatch and v17 task claiming.

## Agent dispatch

The dispatcher converts qualifying observations into a bounded research prompt. It accepts experiment completion, anomaly, stagnation and new strategy. The experiment journal emits events that can wake dispatch for projects with an explicit scope. The observer and resource monitors run without model reasoning. An enabled dispatch tick may consult provider quota only when the queue has work.

| Mode | Behavior |
| --- | --- |
| MANUAL | Persists the prompt for inspection or manual use |
| SUPERVISED | Requires explicit approval for each queued turn |
| AUTONOMOUS | Runs within the configured Agent allowlist, time, task, round and retry budgets |

The current authorized operation is structured text analysis in a fresh scratch directory. This scope reserves zero GPU and requests no agent tools. The adapter invokes the CLI's own restricted mode and respects provider approval behavior. Autonomous deployment for projects that need shell tools, project writes, or training launch requires an additional execution adapter and authority model.

Each dispatch snapshots the goal, criteria, evidence, recorded hypothesis states, model, checkpoint and time budget. Its structured response is stored as the `structured_result` artifact. Result validation checks the response shape and size. Scientific validity stays in the evidence review workflow. Approved rounds carry forward the previous Agent, Session ID, task ID and structured finding. They prefer a different approved Agent for independent review. The context handoff is recorded and bounded. It does not reopen CLI or GUI conversations.

One active execution per Agent and per project is enforced by SQLite. Queue claims, approval state, results, event fingerprints and follow-up creation survive controller restart. An expired in-flight execution with unknown outcome is marked failed for review. Recoverable CLI exit failures have bounded retries. A quota failure backs off, and a retry prefers a different eligible Agent. GNU `timeout` independently supervises local CLI processes. Opt-in setup is required for scheduled Agent dispatch.

Use `preflight` for an experiment design check covering hypothesis, baseline, dataset split, distinct seeds, metric, resource budget, duration and promotion gate. Increased complexity also requires supporting evidence. Supply the same design to `enqueue` to make it part of the experiment fingerprint. This branch contains a built-in validator. The named external `ml-experiment-preflight` package was not available in the checked skill locations.

## CLI capability matrix

| Capability | Codex CLI 0.177.4 | agy CLI 1.6.1 |
| --- | --- | --- |
| Non-interactive invocation | `exec` with stdin | `-p` |
| Structured result | `--output-schema` with JSONL events | `--json-schema` with `--output-format stream-json` |
| Fresh session ID | Observed in `thread.started` | Observed as `result.conversation_id` |
| Native resume advertised by help | `exec resume SESSION_ID` | `--conversation` |
| Verified continuity | Persisted Context Handoff | Persisted Context Handoff |
| Exit and background tracking | Exit code and JSONL, tracked by the DuoAI scheduler | Exit code and stream result, tracked by the DuoAI scheduler |
| Restricted execution | `--sandbox read-only`. Non-interactive approval requests are rejected by the CLI | `--sandbox --mode plan --no-server`. Observed `permission_mode=request-review` |
| GUI Session control | Unverified and disabled for this integration | Unverified and disabled for this integration |

The `capabilities` command runs version and help probes. Real verification used both CLIs, retrieved structured responses and exit values, and verified cross-Agent handoff across three rounds. The pilot used fresh sessions. Native resume and provider quota exhaustion were exercised through capability inspection and queue tests respectively.

## Isolated launch

Run from the v17 worktree. Set `PY` to the interpreter with DuoAI dependencies.

```bash
PY="$HOME/DuoAI-dev/.venv/bin/python"
STATE="$(mktemp -d "$HOME/.duo17-preview.XXXXXX")"
PORT=18757
ctl() { "$PY" engine/research17ctl.py --dev-state "$STATE" --port "$PORT" "$@"; }

printf '%s\n' '{"observe_intersection":true}' | ctl setup
ctl tick </dev/null
"$PY" engine/Duo.py --dev-state "$STATE" --port "$PORT" --no-browser
```

For an isolated research sandbox, use a different state directory. Configure a managed project and opt into Agent dispatch only in that state directory.

```bash
ctl project <<'JSON'
{"project_id":"sandbox-variance","name":"Sandbox variance study","goal":"Review the variance of [1,2,3,4]","mode":"managed","owner":"duo","config":{"dispatch17":{"mode":"AUTONOMOUS","agents":["codex","agy"],"max_rounds":3,"max_tasks":3,"seconds":120,"retry_limit":1}}}
JSON
ctl dispatch-observe <<'JSON'
{"project":"sandbox-variance","trigger":"experiment_completed","evidence":{"data":[1,2,3,4],"sample_variance":1.6666666667,"population_variance":1.25},"seconds_remaining":900}
JSON
ctl dispatch-tick </dev/null
ctl dispatch-status </dev/null
```

Repeat `dispatch-tick` to advance each queued round. To schedule it, pass `{"enable_dispatch":true}` to `setup` in the sandbox and periodically invoke `tick`. The observer preview enables worker health and the v16 read-only Watchdog. It leaves Agent dispatch disabled.

## Validation and rollback

[Validation results](RESEARCH_OS_V17_VALIDATION.md) record the live pilot, isolated tests and observer status.

The isolated deployment uses `duo17-preview.service` on loopback port 18757 and `duo17-observer.timer`. To roll back the preview, stop these dedicated units.

```bash
systemctl --user stop duo17-observer.timer duo17-observer.service duo17-preview.service
```

Keep the isolated state directory to retain test and monitoring evidence. For a future production rollout, capture a SQLite online backup and record the deployed revision and service configuration before the approved maintenance window. Roll back the source revision and stop the newly enabled dispatch schedule if needed. Additive tables may remain in place to preserve their audit trail. A production cutover is deferred until the Intersection research is safe.
