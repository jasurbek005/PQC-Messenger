# Handshake Commit and Recovery State Specification

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Related decision: ADR-HS-002
- Status: Research draft
- Implementation status: Not implemented
- Production approval: Not granted

## 2. Objectives

Prevent partial session activation.

Preserve handshake replay consumption.

Prevent duplicate session installation
and counter reinitialization.

Resolve uncertain transaction outcomes
without retaining plaintext handshake keys.

Prevent premature responder M4 release.

## 3. Durable installation intent

Persist a non-secret installation intent
before entering the activation transaction.

The intent must bind:

- Installation identifier.
- Handshake replay reservation.
- Expected session identifier.
- Local role.
- Protocol version and suite.
- Local and peer identity binding.
- Final transcript binding.
- Expected immutable session metadata.
- Context generation.
- Trust revision.
- Required completion record identity.

The intent must not contain plaintext
traffic keys or ephemeral private keys.

The intent is not an active session.

The intent must not authorize a new
installation after process restart.

Its purpose is durable reconciliation.

## 4. Intent persistence uncertainty

Do not begin the activation transaction
until intent persistence is confirmed.

An uncertain intent write must be
reconciled before further progression.

An unavailable database is not proof
that the intent is absent.

The replay reservation and intent
lifecycle must be coordinated.

Do not create an unrelated second
installation intent for the same attempt.

## 5. Atomic activation transaction

The transaction must validate the
expected installation intent.

It must create the encrypted keys,
session metadata, counter state and
required responder completion record.

Consume the handshake replay reservation.

Mark the installation intent committed.

All required changes must commit together.

Use create-only semantics.

Do not overwrite existing session state.

## 6. Commit outcome classification

DURABLE:

A successful transaction is confirmed.

Activation still requires current
security policy and consistent records.

FAILED:

The transaction is confirmed not committed.

The relevant writer must have stopped.

Finalize the required replay disposition
before declaring terminal abort.

UNKNOWN:

The durable result is uncertain.

Block traffic and responder M4 release.

Do not blindly retry or abort.

Require durable reconciliation.

## 7. Recovery entry

Enter recovery after:

- Uncertain transaction outcome.
- Timeout during an unresolved commit.
- Cancellation during an unresolved commit.
- Process death with an outstanding intent.
- Restart with unresolved installation state.
- Inconsistent session storage observations.

Recovery must not depend on retaining
plaintext handshake secrets.

## 8. Recovery observation requirements

Use a consistent database snapshot.

Establish that no previous writer can
still commit the installation.

Do not infer writer termination solely
from coroutine cancellation or timeout.

Coordinate recovery with the transaction
owner and installation generation.

Do not reconcile against a stale snapshot.

## 9. Complete matching installation

Verify the expected immutable binding.

Verify the encrypted key record.

Authenticate and unwrap the key record.

Validate outgoing and incoming counters.

Validate consumed replay state.

Validate required completion metadata.

Recheck current trust and authorization.

Only then permit authenticated traffic.

Recovery must not reinstall keys.

Recovery must not initialize counters.

## 10. Confirmed absent installation

Absence requires a successful,
consistent storage observation.

The previous writer must be unable
to commit later.

No conflicting installation may exist.

Apply the required durable replay
abort disposition.

Only after that disposition is confirmed
may the attempt become ABORTED.

Never regenerate the original
handshake secrets to retry installation.

## 11. Conflicting and partial records

Block application traffic.

Do not overwrite conflicting records.

Do not synthesize missing counters.

Do not recreate missing key material.

Do not delete replay records to
make the installation appear consistent.

Require an explicit recovery procedure.

## 12. Unavailable or corrupted storage

Database unavailability requires recovery.

Missing wrapping keys block activation.

Corrupted encrypted records block activation.

A failed read is not proof of absence.

Do not silently replace a wrapping key.

Do not fall back to legacy storage.

Preserve unresolved security state.

## 13. Responder M4 recovery

Release M4 only after confirming
a complete matching installation.

Recheck current trust and session policy.

Retransmit exact cached M4 bytes only.

Respect response retention and budgets.

Do not regenerate M4 from old secrets.

Cache expiry does not authorize
session reinstallation.

A missing unexpired required completion
record is inconsistent storage.

A legitimately expired response record
must be distinguishable from corruption.

## 14. Initiator recovery

An initiator installation intent may
be issued only after verified M4.

Recovery must confirm the original
authenticated session binding.

Duplicate M4 must not reset counters.

Do not resume an interrupted handshake
using missing ephemeral private keys.

A new attempt requires fresh identity
and ephemeral handshake material.

## 15. Cancellation and timeout

Before transaction entry, cancellation
may abort a confirmed uncommitted attempt.

During an uncertain commit, cancellation
must enter RECOVERY_REQUIRED.

Neither timeout nor cancellation proves
that a database transaction rolled back.

Do not release buffers still owned
by an executing worker.

This rule supersedes the simplified
COMMITTING abort behavior in earlier
initiator reference models.

## 16. Restart and reboot

Discover unresolved durable intents
before enabling authenticated traffic.

Reconcile each relevant installation.

Do not restore process-local capabilities.

Do not reuse monotonic deadlines from
a previous boot as current deadlines.

Expired pending handshakes require
safe replay disposition.

An already committed session is not
invalidated solely by expiration of
its original handshake deadline.

## 17. Trust and activation

A committed session may remain blocked.

Current trust policy must be checked
before traffic and M4 release.

A trust revision change must not be
silently ignored.

Recovery must not restore revoked
authorization from stale intent metadata.

Trust updates and activation require
a defined synchronization boundary.

## 18. Recovery invariants

CR-I01: No commit without durable intent.

CR-I02: No activation from outcome alone.

CR-I03: No activation with partial records.

CR-I04: No activation with conflicting records.

CR-I05: No blind abort during uncertain commit.

CR-I06: No blind installation retry.

CR-I07: No counter reinitialization.

CR-I08: No replay reopening.

CR-I09: No premature M4 release.

CR-I10: No abort before durable disposition.

CR-I11: No recovery from stale writer state.

CR-I12: No legacy fallback.

## 19. Remaining design requirements

Define the exact durable intent schema.

Define intent and reservation quotas.

Define consistent snapshot acquisition.

Define transaction writer ownership.

Define authenticated metadata encoding.

Define terminal intent retention.

Define recovery after interrupted abort.

Define completed M4 expiry representation.

Define corruption handling procedures.

Define backup and rollback protection.

## 20. Validation limitations

The reference model uses symbolic
storage snapshots and policy flags.

No Room transaction is executed.

No database durability is measured.

No actual counter record is preserved.

No real key unwrapping is performed.

No concurrent writer is exercised.

No process death or reboot is tested.

Recovery after restoration of an older
complete database snapshot is unresolved.

Production approval is not granted.
