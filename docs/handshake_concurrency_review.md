# Handshake Concurrency Security Review

Version: 0.1
Status: Research review
Protocol: PQC Messenger Handshake v1
Production approval: NOT GRANTED

## 1. Purpose

Review concurrency ownership, cancellation,
trust synchronization, lock ordering,
persistent replay reservation and resource
admission research.

This is an internal engineering review,
not an independent security assessment.

## 2. Evidence classification

E1: Written design requirements.

E2: Sequential symbolic reference models.

E3: Actual Python threads and locks.

E4: Host SQLite transaction tests.

E5: Android production integration tests.

E6: Independent security assessment.

The new concurrency architecture currently
has evidence at levels E1 through E4.

E5 and E6 remain outstanding.

Historical Android tests do not validate
the new handshake concurrency architecture.

## 3. Reference evidence

Python unittest methods: 55.

Concurrent transition scenarios: 900.

Trust transaction scenarios: 212.

Lock ordering scenarios: 427.

Concurrent resource SQLite scenarios: 128.

Scheduler scenarios: 300.

Earlier SQLite activation scenarios: 100.

Total SQLite scenarios: 440.

Cancellation symbolic assertions: 3739.

Scenario executions do not represent
exhaustive or unique execution schedules.

Repeated regression runs are not counted
as new test definitions.

## 4. Coordinator architecture

A serialized coordinator must own protocol
state transitions.

Cryptographic workers receive immutable
inputs and exclusive temporary secret
ownership.

Worker results must be fenced against
context identity, attempt generation,
operation identity, expected protocol state,
trust revision and deadline.

The production execution mechanism remains
subject to implementation review.

## 5. Security invariants

CI-01: At most one authorized worker owns
a particular operation.

CI-02: Foreign or stale worker results
cannot publish protocol state.

CI-03: Cancellation does not imply
worker termination.

CI-04: Worker-owned secrets cannot be
destroyed by another owner.

CI-05: Commit ownership is exclusive.

CI-06: Uncertain commit outcomes require
durable reconciliation.

CI-07: Trust validation and installation
share an authoritative transaction boundary.

CI-08: Revoked trust cannot authorize
new session operations.

CI-09: Replay reservation and capacity
validation are atomic.

CI-10: Terminal replay records cannot
silently reopen.

CI-11: Application lock acquisition follows
the approved synchronization hierarchy.

CI-12: External operations do not wait
under application locks.

CI-13: Responder M4 cannot be published
before durable authorized activation.

CI-14: Worker admission remains bounded.

CI-15: Recovery retains resource ownership
until safe durable disposition.

These are required invariants, not claims
that production already satisfies them.

## 6. Open finding registry

CS-001 | CRITICAL | OPEN
Production handshake coordinator is absent.
Reference serialization is not production
state ownership.

CS-002 | CRITICAL | OPEN
Authenticated atomic activation remains
unimplemented in production.
Legacy session installation must not bypass
the authenticated installation contract.

CS-003 | HIGH | OPEN
Actual Kotlin coroutine cancellation and
secret ownership transfer remain untested.

CS-004 | HIGH | OPEN
Durable writer fencing and exclusive
recovery ownership remain unimplemented.

CS-005 | HIGH | OPEN
Trust mutation and traffic admission require
a shared linearization policy.
In-flight traffic behavior is unresolved.

CS-006 | HIGH | OPEN
Responder M4 publication can race with
trust mutation unless release is fenced.
No actual network publication was tested.

CS-007 | HIGH | OPEN
Scheduler completion uses plain identifiers.
Reusing an identifier can allow a stale
completion to affect a newer operation.
Generation-bound capabilities are required.

CS-008 | HIGH | OPEN
Scheduler admission and persistent replay
reservation are separate reference components.
Their failure and rollback coordination
requires implementation.

CS-009 | HIGH | OPEN
Deadline enforcement and cancellation are
not integrated into the concurrent scheduler.

CS-010 | HIGH | OPEN
Python thread-local lock tracking cannot
be transferred directly to coroutines.
Coroutine-compatible ownership is required.

CS-011 | HIGH | OPEN
Persistent tombstone exhaustion and
database rollback remain unresolved.
Automatic replay record deletion is unsafe
without an approved retention protocol.

CS-012 | HIGH | OPEN
Synthetic bytearray cleanup does not prove
JVM or provider secret memory erasure.

CS-013 | MEDIUM | OPEN
Starvation, fairness and sustained contention
have not been characterized.

CS-014 | HIGH | OPEN
Android Room, Keystore, process lifecycle
and coroutine integration remain untested
for the new architecture.

CS-015 | HIGH | OPEN
Independent security assessment remains
outstanding.

## 7. Cancellation model limitations

The cancellation model is sequential.

Authentication, trust and durable state
are represented symbolically.

It does not execute actual cryptography
or coroutine cancellation.

Commit entry requires authoritative trust
revalidation, not only a previously
validated worker result.

A worker returning ownership must not
implicitly authorize stale result publication.

## 8. Concurrent transition limitations

The reference uses actual Python threads.

One lock serializes context transitions.

The model does not exercise all protocol
states or actual provider operations.

Deadline checks are absent from this
concurrent reference implementation.

Recovery uses symbolic completion inputs.

The installation count is symbolic.

No actual database installation occurs
inside the concurrent coordinator model.

## 9. Trust transaction limitations

The SQLite prototype demonstrates selected
installation and revocation orderings.

Its trust and session schema is not the
complete authenticated activation schema.

A successful admission read does not
authorize arbitrary later publication.

Trust restoration requires a new revision
and a fresh authenticated handshake.

Revision overflow and rollback must
be addressed in production.

## 10. Lock ordering limitations

Proposed application lock ranks:

Registry: 10.
Context: 20.
Session: 30.

Strict rank ordering prevents circular
acquisition among compliant application locks.

It does not prove global deadlock freedom.

Database, provider, scheduler and network
dependencies require separate analysis.

The reference external-operation guard
does not instrument actual external calls.

## 11. Resource limitations

The reference enforces:

Global pending and recovery limit: 64.

Per-peer pending and recovery limit: 2.

Logical running jobs: 4.

Logical waiting jobs: 16.

These limits remain provisional.

The scheduler does not execute actual
cryptographic jobs.

Completed M4 cache capacity is not tested
by the concurrent resource prototype.

Pre-authentication rate limiting and bounded
transport reading remain required.

## 12. Persistent replay limitations

Canonical replay identity binds local role,
local identity, peer identity and handshake ID.

Synthetic identities are not authenticated.

The resource prototype permits test-only
terminal replay transitions.

Those transitions must not be exposed
as production installation authorization.

Recovery finalization requires durable
reconciliation and exclusive ownership.

The resource transition helper currently
uses responder role 2 only.

Initiator reservation lifecycle coverage
requires additional validation.

## 13. Production implementation gates

CG-01: Serialized protocol coordinator.

CG-02: Generation-bound operation tickets.

CG-03: Exclusive secret ownership transfer.

CG-04: Coroutine cancellation and cleanup.

CG-05: Immutable deadlines and bounded work.

CG-06: Authenticated installation capability.

CG-07: Atomic Room activation transaction.

CG-08: Durable writer ownership and fencing.

CG-09: Consistent recovery reconciliation.

CG-10: Transaction-bound trust validation.

CG-11: Revocation and traffic release policy.

CG-12: Exact cached M4 publication fencing.

CG-13: Coroutine-compatible lock discipline.

CG-14: Atomic resource reservation.

CG-15: Bounded worker scheduler integration.

CG-16: Replay retention and exhaustion policy.

CG-17: Android concurrency and crash tests.

CG-18: Independent security review.

All gates remain production requirements.

Passing a reference test does not close
the corresponding production gate.

## 14. Required adversarial scenarios

CT-01: Duplicate concurrent M1 admission.

CT-02: Conflicting M1 with same replay identity.

CT-03: Duplicate concurrent M2 processing.

CT-04: Duplicate concurrent M3 processing.

CT-05: Duplicate concurrent M4 processing.

CT-06: Cancellation during encapsulation.

CT-07: Cancellation during decapsulation.

CT-08: Timeout during signature verification.

CT-09: Stale worker completion after cancellation.

CT-10: Stale completion after identifier reuse.

CT-11: Concurrent installation attempts.

CT-12: Trust revocation before installation.

CT-13: Trust revocation after installation.

CT-14: Trust revocation during traffic release.

CT-15: Trust revocation during M4 release.

CT-16: Concurrent recovery ownership attempts.

CT-17: Process death during transaction execution.

CT-18: Process death after durable commit.

CT-19: Resource saturation during recovery.

CT-20: Storage exhaustion during reservation.

CT-21: Scheduler failure after reservation.

CT-22: Lock contention and starvation.

CT-23: Concurrent session close and traffic.

CT-24: Concurrent outgoing counter allocation.

These are required future integration tests.

## 15. Review disposition

Reference concurrency research: reviewed.

Production implementation: not approved.

Open findings: 15.

Production implementation gates: 18.

Required adversarial scenarios: 24.

Existing reference evidence supports
selected design properties.

It does not establish complete protocol
security, thread safety or production
readiness.

## 16. Next phase

Proceed to integrated state machine
reference testing.

Exercise protocol state, cancellation,
ownership, replay, trust and durable
activation together.

Resolve contradictory behavior across
earlier reference models.

Preserve the production baseline until
the implementation plan is reviewed.

## 17. Conclusion

Concurrency security requires coordinated
protocol state, operation ownership,
trust, persistence and resource management.

The research phase has identified required
controls and remaining implementation gaps.

Production security approval is not granted.
