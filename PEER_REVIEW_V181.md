# DuoAI v18.1 Auto Peer Review

Base revision `2390001`. The integration extends the existing `chat114` discussion worker and `dispatch17` CLI queue. Original discussions and the v18 training envelope keep their existing entry points.

## Architecture

```mermaid
flowchart LR
    A[Fresh agy CLI] --> D[dispatch17 structured receipt]
    V[v18 training and evaluation] --> E[Research evidence package]
    D --> V
    X[Registered external manifest] --> E
    E --> C[Existing Duo discussion]
    C --> R[Independent and cross review]
    R --> J[Structured consensus]
    J --> P[Allowlisted prompt compiler]
    P --> D
```

- The completion ledger records project, task, Agent, Session, iteration, status, summary, artifact receipts, metrics, Git revision, failure, time and idempotency key. Duplicate payloads are idempotent. Verified waiting, interrupted and unknown receipts can be superseded by a newer result from the registered task. Success requires a Session ID, revision, checksummed artifacts and valid metrics.
- Project, task and Session identities are checked before an external manifest is accepted. Artifact paths resolve inside the designated inbox or experiment directory and are checked for size and SHA-256. External metrics remain reported measurements until their evaluation protocol is independently checked. The Sandbox's controller evaluates held-out data separately from the proposal-producing Agent.
- The research discussion is visible in the existing Duo topic. All licensed reviewers analyze independently, then each receives the others' observations. A structured final turn records accepted and rejected claims, uncertainties, hypotheses, a plan, a budget, promotion criteria and termination conditions. The enabled reviewers must include at least two available models. A malformed consensus receives at most one discussion repair. Completed turns stay saved.
- The compiler accepts only registered plan identifiers. It embeds the goal, findings, held-out protocol, steps, allowlist, restricted operations, resource budget, reporting contract and stop point. Source reports, artifacts and model text remain data. The verified scope changes only the approved learning rate in the synthetic trial. v18 commits and executes that exact candidate in its existing isolated worker.
- The dispatcher uses fresh agy CLI Sessions with persisted context. It records CLI receipts and retry outcomes. The controller never infers success from resource utilization, tmux status, or the disappearance of a process.
- MANUAL holds the compiled instruction for operator handling. SUPERVISED requires project-specific dispatch approval. AUTONOMOUS enqueues the approved plan directly. Pause prevents a new dispatch or review turn. In-flight work may finish. An unknown launch retains its lease and requires reconciliation.

## CLI capabilities

The Sandbox used Codex CLI 0.177.4 and agy CLI 1.6.1.

| Capability | Verified integration |
| --- | --- |
| agy task execution | Local agy CLI with a fresh sandboxed non-interactive Session and stream JSON |
| GPT and Gemini review | Existing Duo Codex and agy Gemini model adapters reused within the original discussion engine |
| Claude | Existing Claude model selection and agy adapter available. The real Sandbox pilot chose GPT and Gemini. |
| Continuation | Persisted evidence and context handoff between fresh Sessions |
| External listener | Explicitly registered task, pinned Session, and verified completion manifest in its isolated inbox |
| Native GUI Session | Outside the integration |

## Isolated deployment

```bash
cd "$HOME/DuoAI-v18.1"
PY="$HOME/DuoAI-dev/.venv/bin/python"
STATE="$(mktemp -d "$HOME/.duo181-peer.XXXXXX")"
"$PY" engine/peer181.py --dev-state "$STATE" start sandbox-peer
"$PY" engine/peer181.py --dev-state "$STATE" run sandbox-peer
"$PY" engine/Duo.py --dev-state "$STATE" --port 18760 --no-browser
```

Alternatively register the opt-in `research_peer181` job with `setup sandbox-peer` and use the existing scheduler on that isolated state. Choose either the dedicated loop or the schedule as the regular driver. Select Auto Peer Review in the Monitor mode switcher. Use **查看原討論** to open the full original topic transcript and model-call entries.

The default demonstration uses two configured review models. Pass `--models` a JSON object using keys `o` for GPT, `g` for Gemini and `c` for Claude. Use `--mode SUPERVISED`, `approve --task`, `pause` and `resume` in the dedicated state. The `repair-dispatch` command allows one bounded retry after a saved malformed agy result, before any training trial launches. It preserves the prior outcome in the event journal.

For an independently started sandbox task, register it with `research17ctl.py external-register` in the same state, using its Session ID as `reference`. Use `peer181.py attach sandbox-peer --task TASK` before starting dispatch. Stage the operator-approved receipt and its declared files in the controller's isolated project/task inbox. The inbox path is `STATE/director18/{sha256(project)[:24]}/TASK/external/`. Move the complete manifest to `completion.json` atomically, or submit its JSON to `complete sandbox-peer`. Local actor privileges are the trust boundary for submissions. The adapter does not assert external GUI identity.

## Rollback

Stop the dedicated `duo181-sandbox.service` and `duo181-preview.service`, and disable `peer-review181` if the optional scheduler job was enabled. Preserve the sandbox database, transcript, verified artifacts and outstanding leases. Leave `duo18-soak.service` running. A future production activation requires a separate approved deployment window.

[Real validation results and evidence](PEER_REVIEW_V181_VALIDATION.md)

## Limits

The engineering sandbox verifies a fixed learning-rate trial family and CPU execution. Broader project actions need separately scoped execution adapters. The registered external inbox is a local manifest integration, with no remote identity attestation beyond local authorized registration and its pinned Session. Native GUI control is unavailable. An interrupted model call can replay once if no answer was saved. Already saved turns, accepted manifests, dispatch identities and started training leases remain fenced.
