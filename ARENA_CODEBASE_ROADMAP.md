# v14 — adaptive routing and code intelligence development checkpoint

Base: RC4 recovery + Shared Memory M1–M6 development patch. This reconstructs
selected missing roadmap capabilities, not the original RC5–RC9.5 source.
No packaging, deployment, provider login, or live model calls in this checkpoint.

## Arena / routing
- One append-only SQLite observation table in the existing runtime database, added
  via CREATE IF NOT EXISTS; no destructive migration.
- Response validity is distinct from runtime acceptance. Track actual selected
  provider, model ID (not inferred from display labels), effort, stage, topic,
  task type, and task/job reference. Quota and unavailable are not quality failures.
- Persist model identity when the implementation task is registered. Record
  final execution only when the supervisor returns real steps with integer exits
  and acceptance evidence (or actual nonzero program exit 1–124). Exclude blocked
  tasks, missing proof on successful exit, drafts, and unattributed re-validation.
  A failed task is a failed acceptance attempt, not proof of model causation.
- Dedup by job+call and task ID. No LLM evaluator pretending to verify code.
- Default mode collects observations only. DUO_ARENA_ROUTING=1 opts in to
  adaptive routing and preflight official quota checks. Respect existing model
  scope, GPT manual pause and independent review. Preserve pending Herdr job;
  do not start duplicate calls. Use Fable for deep plan or independent review
  if available, not a default implementation worker. Codex existing low/medium
  stages remain in force. Fable CLI has separate unknown quota, not inferred
  from Antigravity; an actual quota error can exclude it.
- If eligible routes are quota exhausted, pause and preserve state for manual
  continue. Unknown quota is not proof of exhaustion; try allowed unknown
  routes only if needed. Missing CLI produces blocked status.
- Only rank implementation routes with explicit plan.task_type (validated
  against actual execution task type), same topic, same model+effort+stage,
  at least five measured attempts for *each* compared route, and same task type.
  Smoothed acceptance rates are observational, not a fair randomized trial.
  Retain role order when evidence is insufficient. Format alone never ranks.
- Usage page has optional per-topic Arena panel; duoctl arena TOPIC uses existing
  API. Reports describe counts, not an invented universal quality score.

## Matched benchmark
arena_benchmark14.py has three small deterministic text/JSON fixtures:
deduplication, minimal change planning (target scope, test command, no
 dependencies), paired evaluation arithmetic. All requested candidates get the
same prompt, exact type-sensitive grader, response, wall time and status in a new
JSONL output. Failed/quota attempts have no fabricated score, subsequent cases
skip a provider with an observed quota error. Requires explicit --run; checks
manual Codex disable. Do not run on behalf of user in this development executor.
Fixture scores do not auto-promote models or assess general coding quality.
Need real matched nontrivial code tasks in isolated executors and independent
acceptance before claiming that one company/model is superior. Human rubric for
answer completeness, feasibility, and Ponytail maintainability is still pending.
Example (host operator only, not deployment):
  python engine/arena_benchmark14.py --candidate o:gpt-6.2-sol:medium --candidate g:gemini-4-neon-high --output arena.jsonl --run
This consumes subscription quota; candidate IDs must actually be authorized.

## Codebase Memory
Use upstream https://github.com/DeusData/codebase-memory-mcp rather than implementing
a second graph engine. Based on upstream CLI Mode: cli --json index_repository
--repo-path, list_projects, search_graph --project --name-pattern. CBM_CACHE_DIR
is per topic. CLI-only user operations:
  python engine/duoctl.py codebase-status TOPIC
  python engine/duoctl.py codebase-index TOPIC
  python engine/duoctl.py codebase-list TOPIC
  python engine/duoctl.py codebase-search TOPIC INDEX_NAME SYMBOL
Indexing only runs explicitly on the registered local workspace; may record source
in local cache, including sensitive content within the project, so choose a
permitted source root. No remote publishing, installation, arbitrary graph query
language, regex from models, indexing via chat, or deletion commands. Existing
file index still works with no tool installed. Result is static source reference,
not execution evidence. CLI contracts tested with mock process output, not a real
CBM binary. Future: tested project-specific MCP integration, scope/coverage
freshness, bounded excerpts in planning; do not auto-share graph cache over Git.

## Release gates
DONE: Arena observations, conservative role-specific routing behind opt-in,
local fixture benchmark, optional upstream CBM CLI adapter, development regression.
PENDING: run live model comparison with real subscription, live upstream CBM on
registered project, review isolated approval mechanism, restore Orca adapter and
remaining RC5–RC9.5 features, end-to-end Odoo/Orca/Windows/Ubuntu tests with a real
empty-workspace autonomous task. Shared Memory M3–M6 production gates remain as in
SHARED_MEMORY_ROADMAP.md. Do not call this a completed v14 release.


## Reliability profile (development)
The previously passed blank-four-step-v1 reports can be rechecked without
model calls or changing the original acceptance. Run:

    python acceptance/review_four_step.py --run /path/to/gemini-run --run /path/to/gpt-run --output /new/review-dir

The explicit paths must contain report.json and the independent candidate
run.py with the recorded SHA256. Uses the existing Docker executor, separate
candidate copies and no network. Four invalid-input cases and three trials of
12 concurrent slots are assessed against host-side JSON evidence. Each
candidate gets a report, process/log evidence and a comparison.json summary.
The probe is functional testing, not tamper-proof against hostile code inside
the writable sandbox, nor a crash-recovery or Windows compatibility test.
FAIL for this additional profile is not a revocation of the original PASS.
No new model usage, database writes, automatic ranking or approval. Three
trials of one candidate are not three independent model generations; retain
the existing minimum matched-run requirement and routing policy.


## Risk-aware comparable evidence
Plans may declare risk_profile=durable for persistent state, background
services, concurrent writes or recovery, with a task_type and corresponding
verification commands. The existing verified command contract remains
authoritative; the profile is a planner classification, not a security
boundary or proof that its tests cover all reliability risks. Deep planning
cannot silently downgrade a durable plan. Independent review remains governed
by the existing decision policy; the profile alone does not add model calls.
Persist the classification with the Arena route on the execution task. Use
the existing task_type column with a reserved suffix for durable observations;
no database migration or new table. Legacy and unspecified evidence stays in
the standard cohort. The report exposes risk_task_types, and the old
task_types view is standard-only. Ranking requires at least five matching
execution attempts per route, within the same topic, task type, risk profile,
stage and model identity. It does not import the offline benchmark as live
routing observations or assert universal model superiority. Extend generic
coverage checking in a future gate; the four-step reliability probe remains
a separate explicitly selected benchmark.
