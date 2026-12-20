# DuoAI v19 deployment and rollback

## Isolated rollout

The production controller remains Ubuntu. The Windows and WSL2 node remains an optional worker. A v19 preview uses another marked SQLite directory and loopback port.

```bash
cd "$HOME/DuoAI-v19"
PY="$HOME/DuoAI-dev/.venv/bin/python"
STATE="$(mktemp -d "$HOME/.duo19-runtime.XXXXXX")"
PORT=18761
ctl() { "$PY" engine/runtime19.py --dev-state "$STATE" --port "$PORT" "$@"; }

ctl setup </dev/null
"$PY" engine/Duo.py --dev-state "$STATE" --port "$PORT" --no-browser
```

Open `http://127.0.0.1:18761/?runtime19=1`. The Runtime button also opens the three-area Workspace from the original site. Create a new project with an explicit goal and approval mode. The existing selected project, capabilities and evidence appear in Projects, Conversation and Activity.

Run the existing schedule entry point against the isolated database. To demonstrate an autonomous loop with an external timer, use the dedicated unit below.

```bash
systemd-run --user --unit=duo19-runtime --on-active=1s --on-unit-active=60s \
  "$PY" "$HOME/DuoAI-v19/engine/duoctl.py" --dev-state "$STATE" --port "$PORT" schedule-tick
```

The same Runtime accepts project and task JSON over stdin. Use `ctl tick` for a manual controller step during testing. CLI project policy accepts the `codex`, `agy` and `claude` backend identifiers. Claude uses the installed agy transport and the approved Claude model route. The paired-research pilot can be enrolled into an isolated state with the existing proven Skill handler.

```bash
"$PY" engine/peer181.py --dev-state "$STATE" start sandbox-runtime --runtime19
```

Drive the resulting skill through the Runtime schedule or the existing dedicated peer loop. Use one normal driver per state. The existing idempotent claim and project scope protect against concurrent requests.

## Operational scope

Provider availability comes from the existing quota adapter. When all permitted routes are exhausted, a queued task keeps its identity and records the quota reason. The next schedule can retry when quota returns. Locks, watch and receipt collection use deterministic paths. Existing running training stays under its original worker owner. The default structured-analysis skill executes a scoped model request and returns a structured product. The paired-research skill executes the proven allowlisted CPU training path.

The preview exercised one browser-submitted task across a service restart. The separate scheduler later completed that exact saved task. Existing v18.1 task IDs, Session IDs and outcomes were checked with a read-only backup rehearsal into an isolated copy.

## Approved production migration and rollback

1. Record the current installed source revision, service units, enabled schedules, allowed origins, Runtime state directory and active project/worker ownership.
2. Take a verified SQLite online backup while preserving secret material in its original protected storage and verify a rehearsal on the copy.
3. Review new project enrollment, tool effects and provider quota policy. Keep active Intersection ownership and existing work outside the cutover.
4. Enable the v19 Runtime schedule only in an authorized window. Use the original UI as the compatibility path when needed.
5. To roll back the isolated preview, stop `duo19-runtime.timer`, `duo19-runtime.service` and `duo19-preview.service`. Preserve the independent state and verify any active dispatch or worker lease before cancellation. In a future production rollback, park v19 tasks before switching source to `e6cef59` and restore the earlier schedule configuration. Keep completed evidence available for later reconciliation.

Production and the v18 soak have their own services and are not part of the isolated unit controls.
