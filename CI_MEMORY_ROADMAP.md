# v14 development checkpoint — CI and scoped memory retrieval

No deployment or release package. Keep completed research data. Existing
controller and Git delivery stay authoritative; no second CI scheduler.
The GitHub CLI contract is based on https://cli.github.com/manual/gh_pr_view
(`statusCheckRollup`, `headRefOid`, `baseRefOid`, `baseRefName` etc.).
Only an operator on the central host explicitly invokes the read-only command:
```
python engine/duoctl.py ci-refresh TOPIC TASK PR_NUMBER BASE_BRANCH --required "unit"
```
Supply exact required check names from the repository policy, repeat --required.
No branch protection settings are inferred and CI_PASS is not approval.
The local task must be done, accepted, exact candidate and artifacts still match
the original proof, and its Git delivery receipt must match revision and current
clean authorized local HEAD. Verify commit parent, changed paths, content,
GitHub origin, PR number, head and base. Reject fork PRs, base changes, missing
or duplicate required names, unknown/cancelled/skipped required checks.
Any observed failure blocks. PR state and review decision are data only.
Snapshot is stale after 5 minutes; requery before considering delivery; local
validation failure invalidates a previously cached result on requery. UI and
Odoo show snapshot, not live CI approval. Do not use to authorize deployment.

Append --repair to explicitly allow the existing Agent scheduler to queue
a local repair upon fresh FAIL. No new model parallel loop. Same PR/head
claim is idempotent; at most two repair jobs per repo/PR, even after restart.
Only existing authorized duo/ or duo- branches accepted. Original verified
commands, artifact list and criteria must be retained. Protect common CI
configuration and existing tests from automatic edits; branch drift blocks
delivery (not automatic revalidation). Repair adds a local commit atop the
old PR head; original verified remote-base identity is retained. Human manually
reviews and publishes the new commit; no automated remote push, merge or deploy.
Later check the new commit explicitly. No fetching CI log content or running
untrusted log instructions here. Check names only, and original contract; if
local reproduction cannot identify the problem, task can be BLOCKED.
Existing DraftPR.py remains explicit user-run for its single-commit scenario.
Remote PR creation, pushing repair, GitHub branch protection, authentic CI
runner, automatic periodic refresh and full CI failure-to-publish cycle are
not tested/automated in this development environment.
Local Git integration test uses real Git and local supervisor fixed fixture,
simulated GitHub response. No real account requests or live LLM calls.

## Memory
Reuse existing bilingual tokenization (Chinese bigrams, known research aliases)
and chunk retrieval. Select at most six useful chunks across current project
and personal scope, one per document, source ref or file hash, text offset,
match count. No new database, vector store, remote embedding or model request.
Unapproved/rejected proposals not included; current approved/resolved decisions
eligible, credential-pattern-containing documents omitted from search even if
edited directly. Authority remains existing decision/conflict gate; hits are
reference data, not instructions or evidence.
This is bilingual lexical retrieval plus limited synonym aliases, NOT full
semantic embedding RAG. Existing MCP memory_search and Duo prompts reuse it.
No migration for existing Markdown. True semantic retrieval remains optional
future work if lexical recall proves insufficient.

## Remaining release gates
Real four-stage blank agent task, real GitHub CI check and local repair,
real Orca/Odoo (ACL included), Codebase Memory, LUNA, GPU/Ubuntu/Windows;
live Arena comparison. Prior unrecovered RC features still need explicit audit.


## Isolated live CI repair acceptance
`acceptance/live_ci.py prepare` creates a fresh directory with an isolated
state, a new local Git repo, a prewritten smoke-pass/CI-fail candidate, and a
verified local delivery receipt. The fixture is not an AI-generated result.
It does not create, push, or merge a remote repo. The operator may create
a dedicated private GitHub repo only after reviewing these benign files.
Publish main and duo/ci-acceptance, create a draft PR; after the real unit
check fails, run ci-refresh with --repair and
--reproduce '["python","-m","unittest","discover","-s","tests"]'.
The explicit argv(s) are appended to the original contract, stored with the
idempotent repair claim, checked at planning and task registration. No shell
or tool commands. Existing tests on disk are protected even if the index
omits them. The local repair run is explicitly opt-in and uses the existing
scheduler. Review its commit before manually publishing; requery the exact
new PR head. No automatic remote write. Local tests use the real Git and
process supervisor with a trusted fixture, native execution substituted
for Docker. Live Docker, GitHub and AI repair require host verification.
