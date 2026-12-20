# Duo dual-host research v3 (opt-in candidate)

This implements the supplied v3 contract incrementally for the current v15
scheduler and SQLite. Existing Odoo, Docker, native execution, model routing, and
secrets remain untouched. This is a trusted operator CLI, not a new sandbox or
an HTTP endpoint allowing arbitrary remote code.

## Setup (on the real hosts, not performed by this change)

- Back up the existing Duo state and stop the old controller's dispatch before
  switching controllers. Keep existing .env and SSH keys outside Git.
- Install the same verified commit's engine/dual_worker15.py on each Linux host.
  The worker requires Python 3.10+, tmux, and for GPU profiles nvidia-smi;
  verify actual framework GPU binding and smoke tests separately. Use one
  dedicated Unix account per physical worker, a consistent physical GPU ordinal
  and the same account for every managed GPU job. Other accounts or unmanaged
  jobs are not coordinated by this lock.
- Verify the remote SSH alias with strict host-key checking and BatchMode.
  Do not disable host-key checking or expose services. The configured Python and
  worker paths must be absolute; the Python path can point to the exact Conda env.
- Copy dual_hosts.example.json to ~/.duo-research/dual_hosts.json (or the
  actual studio.ROOT shown by the current Duo configuration). This JSON
  projection of the v3 hosts.yaml contract uses the standard library and adds
  operator-approved profiles. No parser or deployment dependency added.
  Adjust absolute paths, role tags, GPU availability, topic and approved
  argv; fill frozen SHA-256 entries before expensive experiments. Set file mode
  0600. Never commit an actual config, credentials or result data.
- A profile explicitly authorizes an exact argv per host, maximum runtime,
  required artifacts, and optionally a bounded JSON summary and a completed
  parent Duo job ID (wake_parent). Scripts must write outputs below the
  provided DUO_RUN_DIR and must not daemonize or mutate shared source files.
  Use separately staged immutable code revisions for concurrent tasks.
  GPU capacity is conservatively one exclusive job per physical device.
- Original v3 bootstrap is reference-only: its engine.server, engine.scheduler,
  engine.luna and watch_hosts entrypoints do not match this repository. Do not
  execute that bootstrap blindly; use the current repository's own deployment
  and scheduler CLI. No existing service is automatically enabled.

## Launch / watch / wake

From the controller repository:

    python3 engine/duoctl.py dual-launch exp-001 example-train
    python3 engine/duoctl.py dual-status
    python3 engine/duoctl.py schedule-add research-watch dual_host_watch example-topic --interval 60
    python3 engine/duoctl.py schedule-tick

Use the existing scheduler timer to run schedule-tick once per minute. For
manual reconciliation use dual-watch example-topic. No polling model calls.
The existing agent queue handles optional wake analysis when the parent is
terminal and topic available; without wake_parent the terminal event remains
recorded with an existing LUNA notice, no model call. A >6000-character analysis
prompt stays pending for manual review. The stable integration key is based on
run ID + terminal state. A crash after enqueue and before acknowledgement can
retry safely while existing Agent integration idempotency applies. Wake does not
automatically promote or authorize new training profiles.

Launch is asynchronous; its result is not completion. Controller reserves the
run ID before contacting the chosen host, pins the host config, and does not
retry a possibly accepted launch after timeout. Worker uses an exclusive run
directory and kernel locks, with the GPU lock passed to the training child.
Heartbeat and terminal JSON are atomic. Nonzero exit, timeout, missing artifact
or changed frozen hash cannot become COMPLETE. COMPLETE means worker execution
and declared output checks succeeded, not statistical or model acceptance.
Watch verifies identity and can import a hash-verified JSON summary (<32 KiB).
Other artifacts remain on the worker, with hashes and sizes; transfer and
verify separately before model promotion.

Two consecutive transport failures report HOST_OFFLINE; stale or missing
status is UNKNOWN. Neither is terminal or triggers a duplicate launch.
Recovery reconciles the original run; after host reboot or lost worker
supervisor, uncertain jobs remain blocked for operator inspection (no unsafe
PID killing or inferred completion). A resumed training process needs an
explicit new run ID/profile referencing a compatible checkpoint; exact resume
is algorithm-specific. No distributed gradient synchronization. Host capacity
is based on tracked runs and kernel GPU locks, not dynamic VRAM probing.
This is a cooperative trusted-workload runner, not an OS security boundary.

## Rollback

Disable research-watch via schedule-toggle, allow active worker jobs to finish,
retain state and artifacts, and return to the old branch. Do not kill unrelated
tmux sessions. The new SQLite tables are additive and ignored by prior code.
Physical GPU/SSH/tmux, real model wake and deployment remain acceptance gates
on the actual hosts. See acceptance report for local tests.
