# DuoAI v18.1 real-loop validation

The isolated Sandbox completed three genuine feedback loops. Four separate agy CLI Sessions delivered the initial task and all three follow-up tasks. Each of the first three receipts opened a discussion in the existing engine. Each discussion completed two independent analyses, two cross reviews and one structured decision. The three decisions automatically produced and dispatched the next agy instructions. v18 then ran and evaluated each approved learning-rate variant on Host A.

| Receipt | agy Session | Real held-out mean MSE | Subsequent action |
| --- | --- | --- | --- |
| Initial baseline | `cdf384e9-66df-48b3-bedc-12c847cd8fb7` | 1.373143460460 | Opened discussion 1 |
| Follow-up 1 | `754c2ba8-6273-49aa-8c85-00e61a7cdbbc` | 0.004708219236 | Opened discussion 2 |
| Follow-up 2 | `f2fe47a3-257f-4e80-989c-3ba5fb1a7536` | 0.002733435615 | Opened discussion 3 |
| Follow-up 3 | `13ceb364-08d4-446b-bb92-9985883819e0` | 0.050194699940 | Stopped at the configured loop budget |

The transcript contains 15 successful real model turns from GPT and Gemini. All four agy receipts record exit code 0. The Sandbox did not require manual prompt copying, pasting or submission. A malformed agy response exhausted its initial retry allowance. A bounded adapter repair continued the same task before any associated training launched. The repair and the failed receipts remain in the timeline. CPU shortages paused later trials and they resumed on the original isolated v18 runner when capacity returned. The driver was also paused and restarted against the same persisted state.

[Full event timeline, original visible transcript, model calls, instructions, Agent receipts, Git revisions and artifact checksums](acceptance/duo181_real_peer_loop.json)

The HTTP preview exposed all three discussions and the terminal `BUDGET_EXHAUSTED` state. A headless Chrome test opened Auto Peer Review, checked its three indicators and navigated back to the original discussion topic. Fault tests cover duplicate completion, rejected artifact paths, registered Session identity, approval, exhausted quota and recovery, busy Agent, failed dispatch, malformed consensus, interrupted discussion, operator pause and goal-based stop. Quota and registered external-manifest failures were injected through isolated fixtures. The real pilot established the agy CLI path. The original v18 unattended service and Intersection research were outside the test scope and continued independently.

The engine suite ran 320 tests with 319 passes and one environment-dependent skip. The 35 repository integrations passed. JavaScript syntax validation passed.
