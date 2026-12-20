# Remote execution patterns

Read only for remote GPU/job orchestration. Adapt the commands to the actual host, project, scheduler and shell. Do not assume credentials, paths, devices or packages.

## Launch checklist

1. Confirm SSH/host identity, working directory, executable path and existing scheduler/session ownership. Reuse the scheduler if present; avoid nested tmux.
2. Inspect available VRAM, RAM, storage and relevant active jobs. Plan capacity including simulator workers and replay storage. Do not terminate a PID based solely on a process name. Check identity, owner, command, project path and run record; request authorization when ownership or supersession is unclear.
3. Prepare a unique run directory and session name, record the experiment contract, and write new scripts via quoted heredoc only if changes are required. Never overwrite frozen evaluation files or logs. Use restrictive permissions for sensitive logs; never echo secrets.
4. Activate the correct environment explicitly (absolute interpreter or environment activation that works noninteractively). In direct unmanaged GPU assignments, choose the device from verified availability; for physical GPU 0 use `export CUDA_VISIBLE_DEVICES=0` before Python/framework import. A scheduler/container may remap visible device indices; preserve its assignment.
5. Set strict shell handling (e.g. Bash `set -euo pipefail`). Check actual input probes and smoke artifacts before full training. Launch in one unique tmux session; log with `tee` and preserve the real exit status. Do not mistake the exit status of tmux submission for completion.
6. Provide attach/log/status commands, how to resume, and a clear status written by the job itself. Use a bounded monitor interval rather than busy polling. Avoid duplicate launches if a session or in-flight run already exists.

## Minimal Bash pipe pattern inside a job script

```bash
set -euo pipefail
run_dir="$1"
shift
mkdir -p "$run_dir"
if "$@" 2>&1 | tee -a "$run_dir/train.log"; then
  printf '%s\n' TRAIN_COMMAND_SUCCEEDED
else
  rc=$?
  printf 'TRAIN_COMMAND_FAILED exit=%s\n' "$rc" >&2
  exit "$rc"
fi
```

This is a pattern, not a complete training pipeline: invoke with the actual interpreter and arguments; append project-specific artifact/load/evaluation checks and write COMPLETE only after these pass. Keep log locations different per run. Where logs are piped outside the remote job, preserve exit status on both sides.

For an unmanaged shell launch, use a quoted, project-specific `tmux new-session -d -s ...` invocation with explicit workdir and environment. Check the session's existence and read the log to verify startup. Use graceful project-specific stop/resume commands only for verified superseded runs. Otherwise keep jobs intact and queue work.

## Recovery

Record checkpoint compatibility (architecture, config, algorithm state, dataset/replay version). Save via temporary file + atomic rename where supported. Treat a partially written checkpoint or missing optimizer/replay state as incompatible with exact resume. Verify a fresh load and expected step before resuming. Preserve previous usable checkpoints while training.
