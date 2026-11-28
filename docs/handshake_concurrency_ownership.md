# Handshake Concurrency and Ownership Specification

Version: 0.1
Status: Research draft
Protocol: PQC Messenger Handshake v1
Persistence: ADR-HS-002

## 1. Purpose

Define concurrency, cancellation, ownership and
publication requirements for authenticated handshake
implementation.

This specification does not approve production use.

## 2. Production audit baseline

Production Kotlin files inventoried: 36.
Complete source files reviewed: 10.
Complete source lines reviewed: 1095.

Existing mechanisms:

- Directional storage companion-object lock.
- Room counter allocation transactions.
- Room replay-state transactions.
- Counter compare-and-set updates.
- Volatile database singleton.
- IO dispatcher usage.
- Explicit key cleanup in finally blocks.
- Existing directional concurrency tests.

These mechanisms do not constitute a complete
authenticated handshake concurrency architecture.

## 3. Finding registry

### CC-001: Missing handshake coordinator

Priority: Critical
Status: OPEN

No authenticated handshake coordinator exists
in the audited production inventory.

Require one authoritative transition owner
for each canonical handshake context.

### CC-002: Session lifecycle race

Priority: High
Status: OPEN

DirectionalSecureChatEngine.kt:23-48
DirectionalSecureSessionManager.kt:41-44

A loaded key can remain usable after its
persistent record has been deleted.

Require explicit operation ownership and
session lifecycle linearization.

This is a source-derived race candidate,
not a reproduced runtime exploit.

### CC-003: Cancellation and commit ambiguity

Priority: High
Status: OPEN

Cancellation must not be interpreted as proof
that a database transaction failed.

Unknown outcomes require durable reconciliation.

### CC-004: Mutable buffer ownership

Priority: High
Status: OPEN

ByteArray values are mutable even when their
references are declared using val.

Require exclusive secret ownership and
immutable snapshots of protocol input.

### CC-005: Storage lock scope

Priority: High
Status: OPEN

DirectionalSessionKeyStorage.kt:117-178
DirectionalSessionKeyStorage.kt:180-253
DirectionalSessionKeyStorage.kt:255-263

The storage lock protects individual file
operations, not complete session operations.

Do not treat this lock as an authenticated
session activation boundary.

### CC-006: Worker admission

Priority: High
Status: OPEN

Implement bounded cryptographic worker admission
according to the resource policy.

### CC-007: Timeout and cancellation

Priority: High
Status: OPEN

The production cancellation and timeout search
returned no matching explicit mechanisms.

This does not imply that existing lifecycleScope
coroutines cannot be cancelled.

Require explicit handshake deadline semantics.

### CC-008: Partial HKDF output cleanup

Priority: Medium
Status: OPEN

HkdfSha256.kt:31-58

PRK and previous expansion block are cleaned
in finally.

Partially generated output is not explicitly
cleared when expansion fails.

Require failure-path output cleanup.

### CC-009: Process ownership

Priority: Medium
Status: OPEN

JVM synchronization is not a cross-process lock.

Require a verified single-process ownership
boundary or a separately reviewed multi-process
coordination mechanism.

### CC-010: Handshake concurrency validation

Priority: High
Status: OPEN

Existing tests exercise legacy counter, replay,
storage and directional session operations.

Authenticated handshake race and cancellation
tests remain implementation requirements.

## 4. Coordinator ownership

One coordinator owns each canonical replay key.

The coordinator owns:

- Protocol state.
- Immutable message snapshots.
- Trust revision.
- Attempt generation.
- Deadline.
- Replay reservation.
- Worker ownership.
- Installation capability.
- Commit outcome.

No external caller may mutate coordinator state
directly.

## 5. Serialization

Serialize state transitions per handshake context.

Independent contexts may execute concurrently
within the global resource limits.

Expensive cryptographic operations must not hold
a global registry lock.

Worker results must be revalidated before
publication or state mutation.

## 6. Worker generation

Every admitted worker receives an attempt
generation and an operation identifier.

A worker result is accepted only when:

- Context identity matches.
- Attempt generation matches.
- Operation identifier matches.
- Expected state matches.
- Deadline and trust policy permit progression.
- Ownership has not been invalidated.

Stale results must not advance protocol state.

## 7. Secret ownership

Each mutable secret buffer has one logical owner.

Ownership transfer invalidates the previous
owner's right to access or wipe the buffer.

Cancellation requests do not establish that
a running cryptographic operation has stopped.

Wait for worker completion or explicit ownership
return before wiping worker-owned secrets.

JVM and provider internal copies remain outside
the guaranteed cleanup boundary.

## 8. Cancellation semantics

Before commit entry:

- Stop admitting new work.
- Invalidate pending worker results.
- Wait for ownership return.
- Clear owned temporary secrets.
- Persist abort disposition.

After commit entry:

- Block premature publication.
- Treat ambiguous outcomes as recovery required.
- Reconcile the durable commit record.
- Never infer rollback from cancellation alone.

## 9. Session operation boundary

Authenticated application traffic requires
a durable active session and current policy.

Define a linearization point for operation
admission and session revocation.

After revocation linearizes, no new operation
may be admitted for that session.

In-flight operations must follow an explicit
completion or cancellation policy.

The exact policy for already-admitted traffic
requires a separate design decision.

Already transmitted network bytes cannot
be recalled by local cancellation.

## 10. Locking requirements

Do not suspend while holding a JVM monitor.

Do not perform network transmission while
holding a global registry lock.

Do not wait for worker completion while holding
a lock needed by that worker.

Define and test lock acquisition order before
implementation.

Room transaction boundaries remain authoritative
for durable activation.

## 11. Publication rules

M1, M2 and M3 publication requires the
corresponding valid coordinator transition.

Responder M4 publication requires confirmed
durable activation and current release policy.

Application traffic requires durable activation.

Duplicate messages must not create duplicate
installation operations.

## 12. Concurrency invariants

CI-01: One authoritative owner per context.

CI-02: Stale worker results cannot advance state.

CI-03: No secret wipe while a worker owns it.

CI-04: Cancellation cannot imply transaction rollback.

CI-05: At most one successful session installation.

CI-06: No M4 publication before durable commit.

CI-07: No new traffic admission after revocation.

CI-08: No automatic counter reinitialization.

CI-09: No unbounded worker admission.

CI-10: No cross-context secret ownership transfer.

CI-11: No mutable transcript aliasing.

CI-12: No legacy activation bypass.

## 13. Required validation

CT-01: Concurrent duplicate M1.

CT-02: Concurrent duplicate M2.

CT-03: Concurrent duplicate M3.

CT-04: Concurrent duplicate M4.

CT-05: Worker result after cancellation.

CT-06: Worker result after deadline.

CT-07: Worker result after trust revision change.

CT-08: Cancellation during transaction.

CT-09: Cancellation after durable commit.

CT-10: Recovery competing with live commit owner.

CT-11: Revocation competing with traffic admission.

CT-12: Caller mutation of protocol input.

CT-13: Secret cleanup competing with worker.

CT-14: Independent handshake isolation.

CT-15: Worker and queue saturation.

CT-16: Lock ordering and deadlock validation.

CT-17: Concurrent installation attempts.

CT-18: Counter preservation after recovery.

## 14. Implementation blockers

- Coordinator implementation absent.
- Durable authenticated activation absent.
- Identity trust persistence unresolved.
- Android cancellation behavior unvalidated.
- Provider memory cleanup limitations unresolved.
- Database rollback protection unresolved.
- In-flight revocation policy not selected.
- Independent security review pending.

## 15. Conclusion

The production source inventory supports the
identified implementation requirements.

The concurrency design is not yet implemented.

All ten findings remain open.

Production integration remains blocked.
