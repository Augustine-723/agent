# DuoAI v19.2 dogfooding report

## Maintenance demand

Fix a scheduler starvation bug in DuoAI itself. Both recurring peer drivers used a Dashboard query limited to thirty rows before selecting runnable projects. The regression against v19.1 reproduced an eligible trailing project receiving no scheduler turn.

An isolated Chrome session submitted the request to the existing Workspace API. The Runtime assigned a Codex builder and an independent competitor. agy timed out in the isolated test, so a separate authorized Claude project completed the competing plan. The task roster, exact natural-language demand, implementation proposals, Session IDs, cross-reviews and final reviewer response are preserved in the receipts.

The same isolated fixture evaluated both candidates through the existing offline Docker wrapper. Codex candidate A passed. Claude candidate B failed the existing authorization and expiry contract. The selected candidate moved eligibility selection to the existing database boundary. An operator applied the candidate in the isolated development worktree, connected both existing tick entry points, ran the regression and made implementation commit `fd4f001`. DuoAI's native tool also produced a structured summary of the candidate adjudication. The original Dashboard still caps display at thirty rows.

No provider response or majority vote could authorize a scope change. A final reviewer objected that a Duo-owned lock should block execution. The existing `research17.managed` authority blocks an active foreign lock and allows a Duo-owned lock. The added parity test checks that both selectors produce the same result for those cases. The patch preserves the original policy.

## Delivery evidence

After an isolated preview restart, the existing timer progressed a real project outside the limited Dashboard page to `BLOCKED_APPROVAL`. Its dispatch row has zero attempts, confirming the scheduler found it without bypassing supervised approval. Headless Chrome recovered both the original candidate and the real HTTPS result from the same Workspace.

[Full task, candidate, review, diff, verification and scheduler receipts](acceptance/duo192_runtime_receipts.json)

A follow-up Chrome smoke submitted the JSON summary tool through the rendered Workspace control. The existing schedule completed task `0fe9c090d6c34622bb542765a61c69d0`, and the three-item output matched its artifact hash.
