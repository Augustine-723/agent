# Quota lifecycle acceptance

No provider quota was deliberately consumed to exhaustion. Real executions used available credentials. The agy timeout is a live transport failure and is recorded separately from the injected quota and login scenarios.

| Case | Method and evidence |
| --- | --- |
| Five-hour and weekly limits | Inject a Codex five-hour exhaustion row and Gemini and Claude weekly exhaustion rows into the real quota adapter. No inference call is allowed. |
| All routes exhausted | Existing task remains queued with the quota reason, the original ID and zero attempts used. Deterministic tools remain separately eligible. |
| Recovered route | Inject restored Gemini availability. The same saved task completes through that route with a fixture receipt. |
| Login failure and provider loss | Inject the CLI exit shape, retain the task, then make that route unavailable. The next claim uses another authorized route. This is a failure-response simulation. |
| Priority and deadline | Within one project, a direct user task with higher priority wins the claim; a lower-priority task with an expired deadline never starts. |
| Live provider fallback | agy exhausted its time budget in the isolated competition. The operator cancelled that retry and submitted an independent Claude variant within its own authorized scope. |

Runtime retains the existing quota manager and scheduler. The system stores a durable parked reason in the established queue, with no new sleep worker. Cross-project ordering remains a deployment gap because the Runtime currently visits eligible projects in project ID order. This dogfood work ran in a separate state and used no GPU.
