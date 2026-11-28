# Handshake Timeout and Resource Protection

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Security objectives

Bound handshake processing costs.

Prevent unbounded pending contexts.

Reject oversized input before allocation.

Limit expensive cryptographic operations.

Prevent retransmission from extending
the original handshake lifetime.

Preserve replay and recovery invariants.

## 3. Proposed research limits

Maximum handshake frame: 8601 bytes.

Handshake lifetime: 60000 milliseconds.

Global pending and recovery contexts: 64.

Pending and recovery contexts per
authenticated peer: 2.

Concurrent cryptographic jobs: 4.

Waiting cryptographic jobs: 16.

Minimum retransmission interval:
2000 milliseconds.

Maximum retransmissions per outbound
pending stage: 5.

Completed response cache lifetime:
300000 milliseconds.

Maximum completed response cache
entries: 256.

These values are provisional research
parameters, not benchmarked production
security limits.

## 4. Frame validation

M1: exactly 8601 bytes.
M2: exactly 4601 bytes.
M3: exactly 76 bytes.
M4: exactly 76 bytes.

Validate the bounded header before
allocating the declared payload.

Reject unknown types, versions, suites,
trailing bytes and invalid lengths.

The resource model validates only
message type and total frame size.

Full framing belongs to the codec.

## 5. Admission ordering

Apply bounded transport admission.

Validate frame size and canonical header.

Apply global work and queue budgets.

Resolve trusted identities.

Verify required authentication.

Validate KEM input.

Atomically reserve the replay identity.

Enforce authenticated peer capacity.

Perform expensive KEM operations only
after the required admission gates.

Unauthenticated claimed identity fields
must not grant trusted peer privileges.

Pre-authentication resource limits must
not depend solely on claimed identity.

## 6. Pending context limits

Enforce global and per-peer limits.

Recovery records also occupy capacity.

Do not allocate a second context for
an already admitted handshake identity.

Do not evict unrelated authenticated
contexts solely to admit new requests.

Admission and capacity accounting must
be atomic under concurrent execution.

## 7. Monotonic deadlines

Use a monotonic elapsed-time source
for in-process handshake deadlines.

Android implementation candidate:
SystemClock.elapsedRealtime().

The initial deadline is immutable.

A retransmission must not extend it.

At now >= deadline, reject further
pending handshake progression.

Monotonic timestamps must not be
interpreted across device reboots
without a separate recovery policy.

## 8. Timeout handling

WAIT_M2:
Abort and release owned secrets.

WAIT_M3:
Abort, release owned secrets and retain
the required replay tombstone.

WAIT_M4:
Abort and release owned secrets.

COMMITTING:
Enter recovery when the durable
transaction outcome is uncertain.

RECOVERY_REQUIRED:
Require durable reconciliation.

ESTABLISHED:
Handshake timeout must not delete
an established application session.

Timeout cleanup must not erase buffers
still owned by an executing worker.

## 9. Retransmission limits

Use exact cached protocol messages.

Enforce the minimum retry interval.

Enforce a finite retry budget.

Recheck current trust and deadline.

Apply the same applicable budget to
local retries and duplicate-triggered
responses within a pending stage.

Reset stage-specific retry accounting
only after authenticated progression.

Never reset the absolute deadline.

The reference model covers a single
pending outbound stage only.

## 10. Cryptographic work budgets

Bound running and queued operations.

Reject overflow without creating
unbounded waiting tasks.

Deduplicate admitted work.

Recheck policy and deadline before
executing a queued operation.

Recheck context ownership before
publishing its result.

Do not release a worker's capacity
until the worker has actually stopped.

The sequential model does not implement
worker cancellation or scheduling races.

## 11. Completed response cache

Cache exact authenticated M4 bytes
only after durable completion.

Apply retention and response budgets.

A full cache must not cause an
untracked successful session commit.

Reserve required cache capacity before
installation or reject the attempt.

Cache expiry must not remove replay
tombstones or reset session counters.

Do not regenerate an expired M4.

The final completed-response rate limit
requires further implementation design.

## 12. Persistent resource protection

The response cache is bounded separately
from the persistent replay registry.

Protocol version 1 has no authenticated
M1 timestamp or expiry field.

Safe replay tombstone retirement remains
an unresolved production blocker.

The prototype must fail closed when
configured persistent storage limits
are reached.

Do not silently delete replay records
to admit new handshakes.

Persistent capacity values and recovery
storage budgets require further design.

## 13. Additional implementation work

- Global pre-authentication rate limiter.
- Bounded network frame reader.
- Transport connection limits.
- Per-source admission budgets.
- Authenticated peer rate limits.
- Concurrent job scheduling.
- Cancellation and ownership safety.
- Persistent storage quotas.
- Completed response rate limiting.
- Device-specific CPU and RAM benchmarks.
- Recovery after process death and reboot.

## 14. Validation limitations

The Python model is sequential.

Messages and identities are symbolic.

Authentication is represented by flags.

The clock is simulated.

No actual cryptographic workload,
network traffic or Android scheduling
behavior is measured.

Secret ownership flags do not prove
physical memory zeroization.

No concurrent transaction is executed.

No production approval is granted.
