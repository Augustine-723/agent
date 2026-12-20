# Migration and rollback rehearsal

- Take a SQLite online backup from a read-only source. Keep credential files and live service settings outside the copy.
- Restore the v19.1 isolated Sandbox backup into two fresh marked state directories. Verify SQLite integrity before opening either restore.
- Open the first with v19.2 and the second with v19.1 code extracted from `4d6eca6`. Compare rows, task and Session identifiers, status and results. All 49 table contents matched after both restores. The rehearsal checked eleven dispatch rows, including nine visible entries in the software engineering project.
- v19.2 changes executable selection only. The upgraded selector reads the existing tables; migration adds no schema, rewrites no task identities and needs no backfill.
- For a rollback, disable v19.2 ticks, settle or reconcile active worker claims, keep the database and verified artifacts, and restore the deployed revision and schedule configuration. The prior code can read the same records. Reverting the fix reintroduces the documented scheduling cap.
- The isolated preview and its timer use `duo192-preview.service`, `duo192-runtime.timer` and `duo192-runtime.service`. Stop only those units for an isolated rollback.

The rehearsal uses a genuine prior Sandbox database, not a live production copy. A formal switch needs explicit authorization, verified operational backup and a maintenance window with active research ownership accounted for.
