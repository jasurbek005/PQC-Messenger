# Handshake Lock Ordering and Deadlock Prevention

Version: 0.1
Status: Research prototype
Protocol: PQC Messenger Handshake v1

## 1. Purpose

Define a proposed application lock hierarchy
and prevent circular lock acquisition.

This is not production synchronization code.

## 2. Lock hierarchy

Rank 10: Registry lock.
Rank 20: Handshake context lock.
Rank 30: Session operation lock.

Acquire nested locks in strictly increasing
rank order.

Release nested locks in reverse order.

Recursive acquisition is prohibited.

Multiple locks of the same rank must not
be held simultaneously.

## 3. Registry ownership

Registry operations must remain short.

Do not perform cryptographic work under
the registry lock.

Independent handshake contexts must be
able to progress independently.

## 4. Context ownership

Serialize coordinator state transitions.

Capture immutable work inputs.

Assign operation ownership before
dispatching external work.

Release application locks before
executing expensive operations.

Revalidate generation, trust, deadline
and ownership before publishing results.

## 5. Session ownership

Session operation admission must validate
durable activation and current trust.

Revocation and operation admission require
an explicit linearization boundary.

A lock alone does not establish durable
session authorization.

## 6. External operation boundary

LO-01: No database transaction wait
while holding an application lock.

LO-02: No network I/O under application locks.

LO-03: No cryptographic execution
under application locks.

LO-04: No worker completion wait
under application locks.

LO-05: No external provider operation
under application locks.

These restrictions require integration
with operation ownership and fencing.

## 7. Database interaction

Room transactions remain authoritative
for durable activation.

Application locks cannot replace database
transaction serialization.

Release application locks before entering
the database operation.

Revalidate returned results before
publishing coordinator state.

The database transaction itself must
validate authoritative trust and
installation evidence.

## 8. Cancellation

Cancellation must not destroy secrets
owned by another worker.

Never wait for worker termination while
holding a lock needed by that worker.

Cancellation during commit requires
durable outcome reconciliation.

## 9. Reference validation

Test file:

tests/handshake/test_lock_ordering.py

Eight unittest methods.

Scenario executions:

- Lock permutations: 6
- Recursive acquisition: 3
- Equal rank acquisition: 3
- Exception cleanup: 100
- External operation guards: 15
- Concurrent ordered acquisition: 100
- Reverse order race: 100
- Independent context progress: 100

Total: 427 scenario executions.

## 10. Reference limitations

The prototype uses actual Python locks
and threads.

Thread-local tracking is not equivalent
to Kotlin coroutine ownership.

Coroutines may suspend and resume on
different JVM threads.

The external operation guard is tested
directly, not through actual database,
network or cryptographic operations.

The model does not inspect internal
provider or SQLite locks.

The tests do not prove global absence
of deadlocks or starvation.

The prototype does not implement
durable fencing or operation leases.

## 11. Implementation requirements

Define coroutine-compatible ownership.

Verify registry lifecycle and lock removal.

Reject stale context handles.

Avoid nested cross-context operations.

Validate database and application
ownership interaction.

Test cancellation and exception paths.

Test lock contention and starvation.

Validate Android process boundaries.

## 12. Conclusion

A strictly increasing lock hierarchy
prevents circular acquisition among
locks that obey the hierarchy.

External dependencies require separate
ownership and synchronization rules.

Production approval is not granted.
