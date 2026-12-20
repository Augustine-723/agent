# Legacy migration report

The first cutover boundary is standalone legacy model dispatch and approved local tool execution. `runtime19 adopt-completed` annotates an existing settled `dispatch17` row in place. Existing identity, Session, status, payload, approval, result, idempotency key and history remain in their original rows. There is no mirrored queue. Duplicate adoption is idempotent.

An isolated SQLite backup from the real v17.5 Sandbox retained all three completed legacy dispatches and Sessions. Adoption wrote only versioned metadata into the copy. The live source stayed read-only. The copied data comparison is recorded in the acceptance receipts.

Live or queued legacy work stays with its current driver. A peer-owned task cannot be adopted individually because the peer state machine references its dispatch, discussion and training IDs. A project that is not Duo-managed is ineligible. Migration of `agent9`, `studio`, `orch_queue` and `director18` requires a per-family state and artifact adapter, followed by a draining rehearsal. In particular, recovering worker leases must retain their existing checkpoint and acknowledgement semantics.

The rollback is additive. Disable new task ingress, settle or park v19.1 tool rows, keep the SQLite state, and return to the previous source and schedule. Terminal migration metadata can remain. The older dispatch code has no Tool Runtime claim guard, so queued tool rows must be parked before downgrading.
