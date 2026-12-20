# v19.2 production readiness

## Successful isolated checks

- A persistent Workspace project and its receipts remained visible after restarting only the isolated Ubuntu preview. The preview had four tasks and approximately 24.7 MB of memory at the sampled instant, measured through its systemd unit. This is one idle snapshot.
- The existing Runtime schedule found an eligible project beyond the first thirty Dashboard rows and preserved supervised approval. No new scheduler, database or permanent self-improvement service was installed.
- The earlier v19.1 Sandbox SQLite state was backed up online using a read-only source. Both v19.2 and rollback restores passed integrity checks. The content of all 49 tables matched. The earlier code also read back the prior task and Session identities.
- One authorized public HTTPS recipe ran through the original safe adapter. It returned three branch records from the public GitHub test repository. The raw response digest and artifact digest were verified. No authentication was sent.
- The final engine regression had 339 passes and one environment-dependent skip. The 35 repository integration tests passed. The ownership comparison also passed in the targeted suite.

## Blocked and deferred

The live SSH probe reached Host B. Both the Host A and Host B GPU probes reported external occupancy. Physical dual-host GPU execution is **BLOCKED**. The controller did not take a GPU lease or request external work to stop. Host B stays optional.

Broader production data and settings rehearsals, cross-project fairness, developer tool authorization for arbitrary workspaces and formal service activation remain open. The observed workflow supports a scoped maintenance pilot. Use a copied state and a maintenance window for the next deployment decision. The existing Intersection work and v18 soak continue on their independent services.

The isolated preview is available at `http://127.0.0.1:18763/?runtime19=1`. Its temporary acceptance timer was stopped after validation. The same schedule can be run with the existing `duoctl schedule-tick` command and its isolated state. The rollback and proof are in [Migration and rollback](MIGRATION_AND_ROLLBACK.md).

A second read-only GPU inventory again found both devices busy. Host B answered over SSH and reported available VRAM, while the GPU occupancy check still prevented a compute admission.
