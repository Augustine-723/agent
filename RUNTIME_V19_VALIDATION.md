# DuoAI v19 acceptance

## Real agent and training evidence

The isolated peer skill completed three uninterrupted research feedback rounds. It generated the next instruction from each persisted discussion, selected a permitted executor, collected the structured receipt, and evaluated the resulting CPU trial. No user had to copy or forward a prompt.

| Trial | Execution backend | Runtime role | Held-out mean MSE |
| --- | --- | --- | --- |
| Baseline | Codex | builder | 1.373143460460 |
| First follow-up | agy | investigator | 0.004708219236 |
| Second follow-up | Codex | synthesizer | 0.002733435615 |
| Third follow-up | agy | investigator | 0.050194699940 |

The three independent GPT/Gemini discussions saved fifteen real turns across analysis, cross review and consensus. The budget stopped the loop. The best scored proposal was `rate-050`, evaluated against four matching held-out pairs. Its Code revision is `c6212d33`. Each receipt was separately checked against the worktree artifact checksum. All four workers recorded the isolated CPU reservation.

A separate Claude Sonnet request completed under the same canonical task contract through the agy transport with exit code 0 and Session `accbf7c1-65ef-4d0b-822a-330e8991362d`. This verifies the configured Claude backend without requiring a separate Claude executable. A real Codex general task also returned an independent structured receipt. These small general tasks used synthetic data and no tools.

[Actual execution, review, artifact, ranking and restart receipts](acceptance/duo19_runtime_receipts.json)

## Workspace and restart

Headless Chrome opened Projects, Conversation and Activity, inspected the paired evidence view and submitted a new task. The browser-visible canonical row was queued. Restarting only the isolated preview preserved the same task identity and state. The existing scheduler then completed the saved task through Codex. No duplicate task was required.

The browser exercise exposed an idempotency key shadowing issue when the existing memory table was initialized. The key is now independent of the project and long-term memory lookup iteration. The regression suite covers the initialized-memory case. Project note extraction stays within the selected project, and long-term notes require an explicit project opt-in.

A read-only backup of the actual v18.1 Sandbox database was inspected in a disposable copy. The four original completed dispatch identities, Session IDs and states matched the source, and SQLite integrity validation passed.

## Isolation and fault evidence

- The isolated ledger registered a logical Host B offline condition. Real local Codex and Claude completion receipts remained available while that logical condition held.
- The live Host B SSH inventory found one GPU and active external training. No remote worker or GPU lease was requested. Physical dual-host GPU execution remains unverified.
- Quota exhaustion, persisted queue recovery, event deduplication, authority checks and uncertainty fencing use isolated fault fixtures. The browser-to-scheduler restart and the model and CPU receipts are live observations.
- The v18 soak and existing research services retained their own independent state and units.

## Regression results

The engine suite completed 330 tests with 329 passes and one environment-dependent skip. All 35 repository integration tests passed. The operation-level evidence includes real model execution receipts, the verified four paired training receipts, an original data copy compatibility check and the browser-to-restart-to-schedule path.
