# DuoAI v18 Research Execution

v18 extends v17.5 at `3f6a9de` with an isolated execution pilot for synthetic linear regression. It uses the existing SQLite, event journal, CLI adapters, scheduler and monitor. The director uses its own additive experiment ledger. Intersection belongs to agy and stays outside the director's scope.

## Research and execution path

```mermaid
flowchart LR
    E[Versioned baseline and prior results] --> D[Research director]
    D --> P[Evidence and budget gate]
    P --> A[Fresh engineering CLI session]
    A --> G[Dedicated Git worktree]
    G --> L[Resource reservation and tmux]
    L --> C[Offline training container]
    C --> R[Checkpoint receipt]
    R --> V[Controller held-out evaluation]
    V --> Q[Fresh independent Agent review]
    Q --> D
```

1. The director records a baseline and uses earlier paired metrics, failure evidence and review suggestions to generate a bounded next research task. It plans a single-factor change, a multi-factor candidate and an ablation during the first three iterations.
2. A fresh engineering Agent returns a hypothesis, Python module and next step. The controller commits the module in its own worktree. The Agent CLI remains in text-only restricted mode, while its generated module runs as real code inside the scoped experiment.
3. The worker preflight checks available CPU, RAM and disk. The existing worker coordinator records ownership and reserves resources atomically. tmux launches the trusted training envelope. Only the candidate file enters the pinned, offline Docker image.
4. The worker validates the shape and seeded repeatability of the trained weights. The trusted evaluator scores them against separate held-out seed pairs. The resulting weights and evaluation metrics are retained in a checksummed receipt.
5. A separate review turn receives the original hypothesis, candidate and results. Promotion requires an explicit approval and both a material mean improvement and improvement on at least three paired scores. The director stops at the round budget, the configured target after the initial investigations, or sustained stagnation.
6. The SQLite ledger commits transitions and records evidence. If controller state is lost during a training launch, it can recover a completed receipt without re-executing training. If execution remains uncertain, the coordinator holds the existing lease for review. The pilot restores completed checkpoints and result evidence. Incremental optimizer-state resume is outside this pilot.

The offline monitor polls SQLite, training receipts and resource telemetry without calling a model. Only an engineering or review transition can consume model quota. Genuine provider exhaustion pauses those transitions. Safe training already running in tmux can finish independently.

## Scope and research designs

| Area | v18 implementation |
| --- | --- |
| Operating modes | MANUAL records the plan. SUPERVISED requires approval before execution. AUTONOMOUS runs within the pilot's bounded scope. |
| Resource isolation | The verified trainer uses one CPU, a 256 MiB container limit, no network, no GPU, and a read-only image and source mount. |
| Dual hosts | The opt-in SSH transport probes resources, checks known-host identity, verifies the pinned image and source digest, submits a fixed tmux worker and collects the receipt. Active external training prevents submission. The current trainer is CPU-only. |
| GPU coordination | v17 resource sampling and atomic GPU-lease rules remain intact. NVIDIA telemetry informs the preflight. GPU training execution and live GPU failover require a separately vetted GPU trainer and available resources. |
| Experiment design | `design18.py` generates explicit single-factor, full-factorial and ablation cells and computes paired effects. The autonomous pilot executes one candidate per round. Full factorial cell execution is not part of the verified pilot. |
| Preflight | v18 reuses built-in `preflight17.py` for dataset split, distinct seeds, baseline, budget, resources and promotion gate. The external `ml-experiment-preflight` was not found in the installed locations checked for v17. |
| Research dashboard | An execution-enabled state shows Research Progress, Active Experiments and Required Intervention. The existing monitor retains telemetry and the five work modes. |

[Real experiment evidence and stability status](RESEARCH_EXECUTION_V18_VALIDATION.md)

## CLI evidence

| Capability | Codex 0.177.4 | agy 1.6.1 |
| --- | --- | --- |
| Fresh non-interactive dispatch | `exec` with stdin | `-p` in a fresh embedded process |
| Structured output | `--output-schema` and `--json` | `--json-schema` and `--output-format stream-json` |
| Launch restrictions | Read-only sandbox | Sandbox with plan mode and provider review rules |
| Context handoff | Persisted experiment and prior evidence | Persisted candidate and paired results |
| Native continuation | Help advertises `exec resume` | Help advertises `--conversation` |
| Engineering integration | Source returned as JSON and applied by the scoped controller | Same adapter contract |
| GUI control | Outside this integration | Outside this integration |

The pilot uses new sessions and records exit values. Native continuation was inspected through CLI help. The controller never saves agent credentials or injects prompts into existing conversations.

## Isolated deployment

```bash
cd "$HOME/DuoAI-v18"
PY="$HOME/DuoAI-dev/.venv/bin/python"
STATE="$(mktemp -d "$HOME/.duo18-ml.XXXXXX")"
"$PY" engine/director18.py --dev-state "$STATE" pilot sandbox-regression
"$PY" engine/director18.py --dev-state "$STATE" tick sandbox-regression
"$PY" engine/director18.py --dev-state "$STATE" status sandbox-regression
"$PY" engine/Duo.py --dev-state "$STATE" --port 18758 --no-browser
```

Run the tick command repeatedly or use `setup` to register the opt-in `research_execution18` job for the existing scheduler in that development state. Use `--mode SUPERVISED` and `approve … --task` to exercise approval. Only use `--ssh-alias` with an authorized worker and a clean preflight. An SSH worker requires the pinned Docker image, Python, Docker, tmux and a pre-established trusted SSH alias.

`recover … --task` accepts only a matching completed training receipt. `resume-review … --task` provides one bounded review repair cycle after a structured-output failure. It keeps the original trained evidence and its retry history.

```bash
SOAK="$(mktemp -d "$HOME/.duo18-soak.XXXXXX")"
systemd-run --user --unit=duo18-soak --property=Restart=on-failure \
  "$PY" "$HOME/DuoAI-v18/engine/soak18.py" --dev-state "$SOAK"
journalctl --user -u duo18-soak.service --no-pager
```

The soak records minute slots and runs one offline CPU baseline per hour under a separate database. It records a final result after eight real hours. Eight completed hourly baselines and at least 460 distinct samples are required. It consumes no Agent quota.

## Rollback and Intersection handover gate

Stop the isolated preview and soak units with `systemctl --user stop duo18-preview.service duo18-soak.service`. Keep the independent state directory if the soak or pilot receipts are needed. Retain unfinished experiment leases until the owning process or receipt has been reconciled. A later source rollback can select v17.5 at `3f6a9de` after backing up the database and service configuration during an approved maintenance window.

- Obtain explicit authorization and confirm that the current agy owner has released the project.
- Confirm there are no remaining active runs, or obtain an explicit plan for each running process and its owner.
- Verify the final checkpoint checksum, code revision, seed split, metrics and expected artifacts.
- Resolve all existing host and GPU leases. Confirm compute headroom with fresh telemetry.
- Confirm the state backup, identities and permitted paths. Preserve original rollback and handover evidence.
- Complete the real dual-host execution and unattended-stability gates before production activation.
