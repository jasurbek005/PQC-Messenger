# Handshake Concurrent Persistence and Resources

Version: 0.1
Status: Research prototype
Protocol: PQC Messenger Handshake v1

## 1. Purpose

Validate selected concurrent replay reservation
and resource admission requirements.

## 2. Resource limits

Global pending and recovery contexts: 64.

Pending and recovery contexts per peer: 2.

Running cryptographic jobs: 4.

Waiting cryptographic jobs: 16.

These limits remain provisional.

## 3. Canonical replay identity

Replay keys use SHA-256 over:

- ASCII PQC-Messenger-HS-v1-Replay.
- One-byte local role.
- Local hybrid identity public key.
- Peer hybrid identity public key.
- Handshake identifier.

Identity public keys are 1984 bytes each.

Handshake identifiers are 32 bytes.

The reference uses synthetic public identities.

It does not authenticate those identities.

## 4. Atomic reservation

Replay lookup, global capacity validation,
peer capacity validation and reservation
insertion share one SQLite write transaction.

The reference uses BEGIN IMMEDIATE.

Concurrent requests cannot independently
consume the same remaining capacity slot
through this transaction interface.

## 5. Recovery capacity

Recovery contexts continue consuming
pending capacity.

Cancellation or uncertain commit must not
automatically release recovery capacity.

The prototype intentionally provides no
recovery finalization interface.

Actual finalization requires durable
reconciliation and exclusive ownership.

## 6. Terminal replay records

Consumed and aborted records do not count
toward pending capacity.

Their replay identities remain reserved
against subsequent handshake admission.

The prototype does not delete tombstones.

Persistent storage exhaustion and rollback
remain unresolved.

## 7. Worker scheduler

Admission is serialized under one lock.

At most four jobs may be running.

At most sixteen jobs may be waiting.

Duplicate pending jobs are rejected.

Waiting jobs are promoted in FIFO order.

Completion is accepted only for a running job.

Job identifiers must not be reused while
stale completion events remain possible.

Production requires generation-bound tickets.

## 8. Validation

Test file:

tests/handshake/test_concurrent_resources.py

Nine unittest methods.

SQLite scenario executions:

- Duplicate reservation: 40
- Peer capacity competition: 40
- Global capacity competition: 40
- Recovery capacity: 2
- Terminal replay persistence: 4
- Canonical peer isolation: 2

Total SQLite scenarios: 128.

Scheduler scenario executions:

- Worker saturation: 100
- Duplicate admission: 100
- FIFO and completion: 100

Total scheduler scenarios: 300.

Total scenario executions: 428.

## 9. Persistence limitations

The reference does not implement the complete
authenticated activation transaction.

Terminal transitions are test operations,
not proof of authenticated installation
or confirmed durable abort.

No cryptographic keys are persisted.

No M4 cache is implemented.

The scheduler and SQLite store are separate
reference components.

Atomic coordination between them remains
an implementation requirement.

## 10. Scheduler limitations

Running jobs are logical scheduler records.

No cryptographic computation is executed.

Worker cancellation and deadline expiration
are not implemented.

The scheduler does not validate authenticated
identity or durable reservation ownership.

Job completion uses identifiers rather than
production generation-bound capabilities.

No Android coroutine scheduler is exercised.

## 11. Remaining requirements

- Authenticated pre-admission validation.
- Bounded transport framing.
- Pre-authentication rate limiting.
- Generation-bound worker ownership.
- Deadline and cancellation handling.
- Recovery finalization and durable fencing.
- Completed M4 cache capacity reservation.
- Tombstone storage exhaustion policy.
- Trust and traffic publication synchronization.
- Android Room integration.
- Independent security review.

## 12. Conclusion

Selected concurrent capacity and replay
reservation scenarios are covered by
the reference test suite.

Production integration remains blocked.
