# Handshake Cancellation State Model

Version: 0.1
Status: Research draft
Protocol: PQC Messenger Handshake v1

## 1. Purpose

Specify cancellation, worker completion and
commit recovery coordination.

The model is not a production implementation.

## 2. Lifecycle states

PENDING:
Protocol context can admit authorized work.

READY:
Validated worker result is available.

CANCEL_PENDING:
Cancellation requested; worker ownership remains.

ABORT_PENDING:
Owned secrets cleaned; durable abort required.

COMMITTING:
Authorized installation is in progress.

RECOVERY_REQUIRED:
Installation outcome requires reconciliation.

ESTABLISHED:
Complete durable installation confirmed.

ABORTED:
Durable abort disposition recorded.

These are coordinator lifecycle states, not
replacements for protocol message states.

## 3. Worker ticket

Each admitted operation is bound to:

- Canonical context identity.
- Attempt generation.
- Operation identifier.
- Trust revision.
- Expected protocol state.
- Immutable deadline.
- Exclusive ownership.

Production tickets must be internally issued.

Object identity in the reference model is
not a production security boundary.

## 4. Cancellation before commit

Invalidate the attempt generation.

Block new work and stale result publication.

Cancellation does not imply worker termination.

Do not wipe a worker-owned buffer.

Wait for explicit ownership return.

Clean coordinator-owned temporary secrets.

Persist abort disposition before terminal abort.

## 5. Timeout

Use a monotonic clock within one boot.

Reject progression at or after the deadline.

Timeout must follow the cancellation path.

Do not extend the deadline on retransmission.

Do not reuse monotonic timestamps after reboot.

## 6. Worker completion

Validate the returned worker ticket.

Reject foreign and stale operation results.

A rejected foreign result must not release
another worker's ownership.

The actual worker must return ownership
even when its result is rejected.

Recheck trust and deadline before publication.

## 7. Commit entry

Require authenticated installation authorization.

Require a matching durable commit intent.

Require valid ownership and current policy.

Transfer temporary key ownership to the
installation worker.

Commit entry does not activate the session.

## 8. Cancellation during commit

Transition to recovery required.

Do not infer rollback from cancellation.

Do not wipe installation-worker-owned buffers.

Do not start another installation operation.

Do not release responder M4.

Reconcile only after exclusive recovery
ownership and confirmed writer termination.

## 9. Durable reconciliation

Complete matching installation:

- Validate immutable context binding.
- Validate current trust and release policy.
- Validate required persistent records.
- Validate wrapping-key availability.
- Preserve existing counters.
- Confirm activation without reinstalling.

Confirmed absence:

- Require matching durable intent.
- Require exclusive recovery ownership.
- Persist abort tombstone.
- Do not activate the session.

Mixed, conflicting or unavailable records:

- Block activation.
- Block M4 release.
- Remain in recovery required.

## 10. Secret cleanup

Cleanup is an ownership-controlled operation.

A cancellation request cannot authorize
concurrent destruction of worker-owned secrets.

Provider and JVM internal copies are outside
the guaranteed cleanup boundary.

Production failure paths require finally-based
cleanup and explicit ownership transfer.

## 11. Reference model limitations

The model executes sequentially.

Authentication, trust and durable snapshots
are represented symbolically.

It does not execute Kotlin coroutines.

It does not implement actual cryptography.

It does not perform actual memory wiping.

It does not execute database transactions.

The model does not establish thread safety.

It does not model all protocol message states,
worker scheduling or responder M4 publication.

Commit authorization and trust revalidation
at the transaction boundary remain required.

The installation count is a symbolic observation
of durable state, not an actual database write.

## 12. Implementation requirements

Test cancellation before worker execution.

Test cancellation during cryptographic execution.

Test cancellation after worker completion.

Test cancellation before transaction entry.

Test cancellation during transaction execution.

Test cancellation after durable commit.

Test concurrent recovery ownership.

Test stale result publication.

Test secret ownership return.

Test lock ordering and deadlock resistance.

## 13. Conclusion

Cancellation must preserve ownership safety
and durable transaction semantics.

The reference model supports design validation.

Production integration remains blocked pending
runtime concurrency and Android validation.
