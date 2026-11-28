# Atomic Activation Security Review

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Related decisions: ADR-HS-001, ADR-HS-002
- Review type: Internal research design review
- Implementation status: Not implemented
- Production approval: Not granted

## 2. Review scope

Review authenticated session installation,
atomic persistence and crash recovery.

Review replay consumption, counter
preservation and responder completion.

Review consistency between initiator,
responder and recovery specifications.

This is not an independent security audit.

## 3. Evidence inventory

Authenticated installation contract:

docs/handshake_installation_contract.md

Commit and recovery specification:

docs/handshake_commit_recovery.md

Persistence strategy:

docs/handshake_persistence_decision.md

SQLite failure injection:

docs/handshake_crash_injection.md

Recovery alignment:

docs/handshake_recovery_alignment.md

Executable persistence reference:

tests/handshake/test_sqlite_activation.py

## 4. Evidence classification

E1: Specification and design requirements.

E2: Sequential symbolic model assertions.

E3: Executed host SQLite transaction tests.

E4: Executed Android integration tests.

E5: Independent security assessment.

Atomic activation currently has
E1, E2 and limited E3 evidence.

E4 and E5 evidence for the new
activation architecture is absent.

Historical Android regression results
do not validate this new architecture.

## 5. Historical validation results

Authenticated installation model:

317 assertions passed.

Commit recovery model:

3045 assertions passed.

Recovery alignment model:

738 assertions passed.

SQLite activation:

5 unittest methods covering
100 scenario executions.

Host exception injection:

36 scenarios.

Host SIGKILL process termination:

36 scenarios.

Duplicate installation and counters:

4 scenarios.

Missing and conflicting records:

16 scenarios.

Current policy combinations:

8 scenarios.

These counts describe different
validation mechanisms.

Do not combine them into a claim
of unique security vulnerabilities tested.

## 6. Selected architecture

ADR-HS-002 selects unified transactional
session persistence.

The intended production design uses
a single Room transaction.

Traffic key material must be stored
as authenticated encrypted records.

Session metadata, counter initialization,
replay consumption, required completion
and committed intent must be atomic.

The existing AtomicFile and Room split
must not be used as an equivalent
atomic installation boundary.

## 7. Authorization boundary

An authenticated handshake must issue
a context-bound installation authorization.

The authorization must be single-use.

It must bind role, identities, version,
suite, transcript, SID and generation.

Public constructors or raw traffic keys
must not authorize session installation.

Existing legacy APIs require isolation
from authenticated application traffic.

## 8. Transaction requirements

Use create-only insertion semantics.

Reject conflicting session identifiers.

Do not replace an existing key record.

Do not reset existing counters.

Consume the matching replay reservation.

Persist required responder completion.

Mark the durable intent committed.

Validate affected row counts.

Failure must not expose partial state.

## 9. Recovery requirements

Do not infer rollback from exceptions.

Do not infer writer termination from
coroutine cancellation.

Reconcile against consistent durable state.

Do not blindly retry installation.

Do not blindly abort uncertain commits.

Confirmed absence requires durable
replay abort disposition.

Matching committed state requires
current activation policy validation.

Conflicting or partial state must
block authenticated traffic.

## 10. Security invariant assessment

AI-01: Authenticated installation only.

Design specified; production enforcement open.

AI-02: Atomic activation.

Host SQLite evidence available;
Android Room validation open.

AI-03: No counter reinitialization.

Host duplicate-installation evidence
available; production validation open.

AI-04: Durable replay consumption.

Host single-attempt evidence available;
multi-peer production schema open.

AI-05: No premature M4 release.

Sequential model and host evidence
available; concurrency boundary open.

AI-06: Uncertain commit recovery.

Design and host process termination
evidence available.

Physical durability and concurrent
reconciliation remain open.

AI-07: Current trust enforcement.

Symbolic evidence only.

AI-08: Secret protection.

Lifecycle design specified.

Real authenticated key wrapping and
provider behavior remain open.

## 11. Security findings

AA-001: Legacy installation bypass.

Priority: Critical.
Status: OPEN.

Existing session creation paths must
not bypass authenticated installation.

AA-002: Production atomicity absent.

Priority: Critical.
Status: OPEN.

Implement and test the unified
Room activation transaction.

AA-003: Authenticated key wrapping.

Priority: High.
Status: OPEN.

Define exact versioned AAD encoding,
wrapping key lifecycle and failure behavior.

AA-004: Concurrent writer ownership.

Priority: High.
Status: OPEN.

Define serialization, cancellation,
generation checks and recovery fencing.

AA-005: Trust revocation race.

Priority: High.
Status: OPEN.

Coordinate current trust validation
with activation and traffic release.

AA-006: Completion release race.

Priority: High.
Status: OPEN.

The SQLite reference reads M4 after
its reconciliation transaction.

Production requires coordinated snapshot
and authorization ownership.

AA-007: Database rollback.

Priority: High.
Status: OPEN.

Restoring an older complete database
may restore counters and replay state.

Atomic transactions do not prevent
malicious snapshot rollback.

AA-008: Replay tombstone retention.

Priority: High.
Status: OPEN.

The protocol lacks an authenticated
handshake expiration mechanism.

Do not silently retire tombstones.

Define capacity and fail-closed behavior.

AA-009: Invalid MacR processing budget.

Priority: Medium.
Status: OPEN.

Invalid confirmation must not destroy
an otherwise valid pending context.

Bound repeated verification and
decapsulation work without extending
the original handshake deadline.

AA-010: Completion cache expiry.

Priority: Medium.
Status: OPEN.

Distinguish legitimate expiry from
missing required completion records.

Define reboot and retention semantics.

AA-011: Intent and abort crash recovery.

Priority: High.
Status: OPEN.

Existing crash tests do not terminate
the process during intent creation
or durable abort disposition.

AA-012: Multi-peer replay schema.

Priority: High.
Status: OPEN.

Use the canonical authenticated replay
identity rather than a raw handshake ID.

The current SQLite fixture covers
only one synthetic attempt.

AA-013: Android durability validation.

Priority: High.
Status: OPEN.

Host SQLite results do not establish
Room, Android Keystore or device
power-loss behavior.

AA-014: Independent security assessment.

Priority: High.
Status: OPEN.

Require independent review before
making production security claims.

## 12. Historical model limitations

Earlier state models allowed simplified
abort behavior during COMMITTING.

Recovery alignment supersedes that rule.

Earlier invalid MacR behavior could
terminate a pending initiator attempt.

Recovery alignment specifies packet
drop and candidate-secret cleanup.

Earlier resource models used a raw
handshake identifier as registry key.

Canonical authenticated replay identity
now takes precedence.

The historical models themselves have
not been rewritten or revalidated.

## 13. Implementation acceptance gates

IG-01: Authenticated installation API.

IG-02: Versioned Room migration.

IG-03: Authenticated key wrapping.

IG-04: Atomic transaction implementation.

IG-05: Create-only session persistence.

IG-06: Canonical replay registry.

IG-07: Durable intent lifecycle.

IG-08: Writer ownership and fencing.

IG-09: Consistent recovery observation.

IG-10: Trust and traffic synchronization.

IG-11: Exact cached M4 release.

IG-12: Counter preservation.

IG-13: Bounded resource admission.

IG-14: Android integration regression.

IG-15: Adversarial and concurrency tests.

All implementation gates remain open.

## 14. Review disposition

Atomic activation research design:

Reviewed with open findings.

Host persistence prototype:

Validated within its stated test scope.

Production implementation:

Not completed.

Production deployment:

Not approved.

Proceed to concurrency and ownership
specification before implementing the
authenticated handshake state machine.

Do not interpret this review as
closure of the open security findings.
