# Integrated Initiator Security Review

Version: 0.1
Review date: 2026-11-29
Project: PQC Messenger
Scope: Research prototype

## 1. Review status

COMPLETE WITH OPEN SECURITY FINDINGS

Production approval: NOT GRANTED.

This review covers initiator M1 staging,
M2 authentication, decapsulation authorization,
M3 construction, ephemeral ownership,
cancellation and synchronous concurrency.

It does not approve network publication
or authenticated session activation.

## 2. Source integrity

Base commit:
6b9b207700f6ae7f8b4fd263ed19284764fd1cfc

Audit snapshot SHA-256:
336bdba661a1f793c2bd5d30aaef7c913ce0d3a786027efcb210e3e049e70944

Changed source files: 14
New source files: 11
Modified source files: 3
Total source lines: 5541
Added lines: 4839
Deleted lines: 9
Net new lines: 4830

All 14 extracted source hashes matched
the audit snapshot manifest.

## 3. Regression evidence

Previous baseline: 89 tests
Current regression: 251 tests
New regression tests: 162

| Module | New tests |
|---|---:|
| Canonical M3 | 16 |
| Initiator admission | 32 |
| Ephemeral ownership | 14 |
| WAIT_M2 cancellation | 24 |
| WAIT_M4 cancellation | 20 |
| Integrated receive M2 | 20 |
| Adversarial M2 | 20 |
| Concurrency | 12 |
| Deterministic ordering | 4 |
| Total | 162 |

Reported full regression:
251 tests passed in 20.365 seconds.

SQLite modes:
DELETE and WAL.

Regression execution evidence comes
from the developer terminal reports.

## 4. Validated research invariants

ISI-01: Responder signature authentication
precedes authorized KEM decapsulation.

ISI-02: Durable admission prerequisites
are checked before M2 processing.

ISI-03: Live context and operation ticket
are bound to the handshake.

ISI-04: Retry does not extend the original
handshake deadline.

ISI-05: Invalid signatures do not trigger
decapsulation in tested scenarios.

ISI-06: Invalid MacR does not produce
a staged M3 candidate.

ISI-07: Invalid MacR preserves the original
ephemeral handle for an authorized retry.

ISI-08: Invalid candidate processing
returns the operation to its retry state.

ISI-09: Successful M3 staging follows
ephemeral destruction.

ISI-10: Uncertain destruction blocks
the coordinator and preserves quarantine.

ISI-11: Trust revision and deadline
are rechecked at security boundaries.

ISI-12: M3 is bound to the original
context and transcript.

ISI-13: Tested fatal failures perform
cleanup, durable abort and retirement
or block on uncertain cleanup.

ISI-14: M3 remains internally staged.
No network publication path is provided.

These invariants are supported by
source inspection and reported tests.
They are not formal security proofs.

## 5. Concurrency evidence

Parallel valid M2 processing produced
one staged candidate in tested scenarios.

Parallel invalid signatures produced
no decapsulation.

Cross-context M2 frames were rejected.

Repeated lifecycle tests completed
100 cycles in each SQLite mode.

The uncontrolled receive/cancel races
observed cancellation-first ordering.

Additional deterministic tests exercised
both receive-first and cancel-first
ordering in DELETE and WAL modes.

These tests cover serialized coordinator
entry points, not asynchronous workers.

## 6. Open security findings

### IMA-01 - Network publication authorization

Severity: CRITICAL
Status: OPEN

Internal staging is not permission
to transmit a handshake frame.

An authenticated publication gate
must enforce context, trust, deadline,
ownership and exact frame binding.

### IMA-02 - Physical secret zeroization

Severity: HIGH
Status: OPEN

Python reference removal does not
guarantee physical memory erasure.

Immutable bytes, provider buffers,
exceptions and tracebacks require
additional lifecycle analysis.

### IMA-03 - Process crash recovery

Severity: HIGH
Status: OPEN

Coordinator blocking and quarantine
are process-local.

Process termination, restart and
uncertain provider ownership require
an explicit recovery policy.

### IMA-04 - Global worker ownership

Severity: HIGH
Status: OPEN

A coordinator lock does not establish
exclusive ownership across processes
or independent coordinator instances.

Asynchronous worker cancellation
remains unimplemented.

### IMA-05 - Real provider integration

Severity: HIGH
Status: OPEN

Synthetic provider tests do not establish
real X-Wing or hybrid signature conformance.

The non-consuming decapsulation contract
requires real provider validation.

### IMA-06 - Reboot-safe deadlines

Severity: HIGH
Status: OPEN

Instance-local monotonic clock validation
does not establish reboot-safe timing.

### IMA-07 - Trust race window

Severity: HIGH
Status: OPEN

Trust rechecks are not atomic with
every subsequent operation.

Publication and installation must enforce
their own authorization boundaries.

### IMA-08 - Pre-authentication resource limits

Severity: HIGH
Status: OPEN

Bounded admission alone does not prevent
all signature verification, database
or input-processing exhaustion.

### IMA-09 - Repeated invalid MacR processing

Severity: HIGH
Status: OPEN

Repeated invalid MacR frames can trigger
additional authorized decapsulation work.

Bounded retry and resource policies
must be implemented without extending
the original deadline.

### IMA-10 - Automatic timeout cleanup

Severity: HIGH
Status: OPEN

Explicit cancellation and receive-time
deadline checks are not a background
expiration and retirement mechanism.

### IMA-11 - Cached retransmission

Severity: MEDIUM
Status: OPEN

Duplicate M2 after M3 staging is rejected.

Authenticated exact-frame retransmission
and its resource policy remain deferred.

### IMA-12 - Uncertain provider generation

Severity: HIGH
Status: OPEN

Malformed generation results and provider
exceptions can leave ownership uncertain.

Quarantine may record uncertainty without
a usable private handle.

Provider recovery and ownership contracts
require further validation.

### IMA-13 - Diagnostic admission results

Severity: HIGH
Status: OPEN

AuthenticatedM2 and M3Candidate are
diagnostic or internal data structures.

They are not unforgeable publication
or installation capabilities.

Structural and durable inspection alone
does not establish cryptographic authority.

## 7. Evidence limitations

Synthetic cryptography is used.

Fault injection does not establish
power-loss or process-crash safety.

SQLite integrity checks do not establish
cryptographic storage integrity.

The concurrency tests do not enumerate
all possible thread interleavings.

No physical zeroization guarantee exists.

Android production code is unchanged.

Android instrumentation was not rerun
for this research-model review.

The audit is not an exhaustive independent
line-by-line verification of every dependency.

No formal protocol proof is claimed.

## 8. Next implementation stages

F: Responder M3 authentication and M4 staging.

G: Initiator M4 authentication.

H: Authenticated installation capability.

I: Durable activation and reconciliation.

Network publication and production
integration remain gated on resolution
of the relevant open security findings.

## 9. Final decision

Initiator M2/M3 research implementation:
COMPLETE WITH OPEN SECURITY FINDINGS.

Production approval:
NOT GRANTED.
