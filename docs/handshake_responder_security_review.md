# Responder Coordinator Security Review

Version: 0.1
Date: 2026-11-28
Milestone: 11.7.9.3-D.2-D.6-C
Classification: Research prototype
Production approval: NOT GRANTED

## 1. Scope

This review covers authenticated M1 admission,
durable replay reservation, PRE_M2 operation
tickets, canonical M2 construction, staging,
logical cancellation and context retirement.

Network publication, M3 processing, M4 processing
and authenticated session installation are outside
the completed responder scope.

## 2. Regression evidence

- Original baseline: 55/55.
- Persistent responder regression: 14/14.
- Extended adversarial regression: 20/20.
- Combined regression: 89/89.
- Combined runtime: 15.031 seconds.
- SQLite journal modes: DELETE and WAL.
- Android production source: unchanged.

## 3. Validated research invariants

| ID | Invariant | Result |
|---|---|---|
| RSI-01 | M1 authentication before KEM | PASS |
| RSI-02 | Durable reservation before KEM | PASS |
| RSI-03 | PRE_M2 operation ticket | PASS |
| RSI-04 | Canonical signed M2 and MacR | PASS |
| RSI-05 | Original handshake deadline | PASS |
| RSI-06 | Duplicate encapsulation suppression | PASS |
| RSI-07 | Per-peer capacity | PASS |
| RSI-08 | Global durable capacity | PASS |
| RSI-09 | Trust revision revalidation | PASS |
| RSI-10 | Durable replay tombstones | PASS |
| RSI-11 | Failed operation retirement | PASS |
| RSI-12 | Uncertain transaction fail-closed | PASS |

PASS is limited to the reviewed implementation
and executed research scenarios.

## 4. Resource validation

- Per authenticated peer: two pending contexts.
- Global durable pending limit: 64 contexts.
- Concurrent duplicate admission: one of eight.
- Failure capacity reuse: 100 cycles per mode.
- Cross-coordinator last-slot contention:
  exactly one additional admission.
- Invalid KEM output: six variants per mode.

Cross-coordinator tests use separate coordinator
and store objects in one process. They do not
establish safe multiprocess ownership.

## 5. Failure semantics

Known reservation rejection permits retirement
without modifying an existing replay record.

Unknown reservation outcome blocks the coordinator
and retains unresolved registry state.

Owned pre-intent reservations are durably aborted
before successful context retirement.

Abort failure or uncertain abort outcome blocks
the coordinator.

These rules provide fail-closed behavior, not
automatic crash recovery.

## 6. Open security findings

### RSI-13: Physical secret zeroization

Severity: HIGH
Status: OPEN

Immutable Python secret buffers cannot be reliably
physically erased. Logical reference release must
not be described as guaranteed zeroization.

### RSI-14: Crash recovery and reconciliation

Severity: HIGH
Status: OPEN

Uncertain reservation and abort outcomes require
explicit durable reconciliation and ownership
recovery before normal operation can resume.

### RSI-15: Network publication authority

Severity: CRITICAL
Status: OPEN

M2_STAGED does not authorize network publication.
Trust revision, deadline, context ownership and
publication must be coordinated by a separate gate.

A trust change after the final staging check
remains possible.

### RSI-16: Global worker ownership

Severity: HIGH
Status: OPEN

The synchronous model does not implement global
worker scheduling, bounded queues, asynchronous
cancellation or multiprocess ownership.

### RSI-17: Real cryptographic provider

Severity: HIGH
Status: OPEN

Synthetic signatures and KEM outputs are suitable
for state-machine tests only. They are not secure
cryptographic implementations.

Real provider integration requires separate
known-answer, interoperability and failure tests.

### RSI-18: Reboot-safe timing

Severity: HIGH
Status: OPEN

Clock rollback is rejected within the current
coordinator lifetime. Reboot-safe deadline recovery
has not been implemented.

## 7. Additional limitations

- Fault injection is not a physical power-loss test.
- Database reopening is not a process-crash test.
- SQLite integrity checks are not cryptographic
  integrity or rollback protection.
- Duplicate M1 suppression is not cached M2
  retransmission support.
- The initiator cleanup findings remain open.
- Pre-authentication resource limiting remains open.
- Android instrumentation tests were not rerun
  during this responder research milestone.
- A passing regression suite is not a formal proof.

## 8. Completion decision

Responder M1/M2 staging research milestone:
COMPLETE WITH OPEN SECURITY FINDINGS.

Production readiness: NOT GRANTED.

No network publication or session installation
authority is granted by this review.

## 9. Next milestone

11.7.9.3-D.2-E:
Initiator M2 verification and M3 construction.

Subsequent work must retain all open findings
until their implementation and validation gates
have been satisfied.
