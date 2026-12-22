# v19.1 isolated deployment and rollback

```bash
cd "$HOME/DuoAI-v19.1"
PY="$HOME/DuoAI-dev/.venv/bin/python"
STATE="$(mktemp -d "$HOME/.duo191-runtime.XXXXXX")"
PORT=18762
"$PY" engine/runtime19.py --dev-state "$STATE" --port "$PORT" setup </dev/null
"$PY" engine/Duo.py --dev-state "$STATE" --port "$PORT" --no-browser
```

Open `http://127.0.0.1:18762/?runtime19=1`. Create an isolated Runtime project before granting tools. The grant command accepts JSON with `project_id` and `tool_id`. Inspect tool schemas in Activity. Continue queued tasks using the same opt-in scheduler and existing CLI. The preview does not add a daemon that polls tools.

```bash
printf '%s\n' '{"project_id":"sandbox","tool_id":"native.json-summary"}' |
  "$PY" engine/runtime19.py --dev-state "$STATE" --port "$PORT" grant-tool
"$PY" engine/duoctl.py --dev-state "$STATE" --port "$PORT" schedule-tick
```

To stop the isolated preview, stop `duo191-preview.service`. Disable the Runtime schedule in that state if a separate timer has been provisioned. Keep original certificates, credentials and research stores in place. Before a later production rollout, take a verified online SQLite backup, rehearse it in a marked state directory, review scopes and active ownership, and obtain explicit cutover authorization.

For source rollback, stop new v19.1 ingress, wait for active tool and model children to settle or reconcile their receipt, and park queued v19.1-owned tasks. Restore the earlier schedule policy and source `e88280b`. Keep completed receipt files and additive metadata. The v18 soak, external GPUs, Windows and WSL2 power policy, and the formal service remain independently managed.
