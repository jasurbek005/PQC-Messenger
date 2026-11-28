# Handshake Trust and Transaction Synchronization

Version: 0.1
Status: Research prototype
Protocol: PQC Messenger Handshake v1
Persistence: ADR-HS-002

## 1. Purpose

Prevent stale trust evidence from authorizing
authenticated session installation.

Address trust revocation and installation races.

## 2. Trust revision

Each trusted identity record has a revision.

Verified handshake evidence binds the identity
and its observed trust revision.

Trust changes invalidate older evidence.

Revisions must not be reused or silently reset.

Production revision exhaustion and rollback
handling require explicit validation.

## 3. Transaction boundary

Trust revision validation and authenticated
session installation must occur within the
same authoritative database transaction.

Trust mutations must use the same database
serialization boundary.

A pre-transaction trust check is insufficient.

## 4. Installation linearization

Installation requires the currently trusted
identity and matching trust revision.

A stale revision must not authorize installation.

The reference prototype uses BEGIN IMMEDIATE
to serialize competing SQLite writers.

Production Room behavior requires separate
Android validation.

## 5. Revocation policy

The proposed policy atomically revokes trust
and marks associated sessions as revoked.

If revocation commits first, stale installation
must be rejected.

If installation commits first, subsequent
revocation must invalidate the installed session.

No new operation may be admitted after the
revocation transaction commits.

## 6. Trust restoration

Restoring trust creates a new revision.

Old evidence must remain invalid.

Previously revoked sessions must not
automatically become active again.

A fresh authenticated handshake is required.

## 7. Context isolation

Revocation applies to the affected identity.

Unrelated trusted peers must remain unaffected.

Production identity identifiers must be
canonical and cryptographically bound.

## 8. Traffic admission

Admission checks durable session state,
current trust and matching revision.

The reference admission check is a read
operation, not a durable operation lease.

A successful read alone cannot authorize
later network publication without an
appropriate synchronization boundary.

In-flight operation policy remains unresolved.

## 9. Responder M4 publication

Durable installation alone is insufficient
after trust revocation.

M4 release requires current policy validation.

Release and revocation ordering must be
explicitly defined and tested.

This prototype does not transmit M4.

## 10. Concurrent reference validation

Test file:

tests/handshake/test_trust_transactions.py

Journal modes:

- DELETE
- WAL

Seven unittest methods.

Scenario executions:

- Revocation before installation: 2
- Installation before revocation: 2
- Trust restoration: 2
- Independent peer isolation: 2
- Concurrent install and revoke: 100
- Controlled writer ordering: 4
- Concurrent duplicate installation: 100

Total: 212 scenario executions.

Each scenario uses an isolated temporary
SQLite database.

The concurrent tests use separate connections
and actual Python threads.

## 11. Reference limitations

The prototype does not implement cryptography.

Identity identifiers are synthetic strings.

Session identifiers are synthetic strings.

Trust restoration is not an authenticated
identity verification workflow.

No wrapping keys or actual session keys
are stored.

The schema is not the complete activation
schema defined by ADR-HS-002.

Replay reservation, counters and M4 cache
must be included in production installation.

The test does not establish Android Room
transaction or coroutine behavior.

Concurrent scheduling coverage is incomplete.

The controlled ordering test establishes
the first transaction's ownership before
starting the second operation. It does not
instrument SQLite's internal lock wait.

## 12. Remaining blockers

- Identity trust persistence design.
- Authenticated trust update authorization.
- Trust revision overflow and rollback.
- Integration with complete activation schema.
- Android Room concurrency validation.
- Session operation leases.
- In-flight traffic revocation policy.
- M4 release synchronization.
- Independent security review.

## 13. Conclusion

Trust and installation must share a durable
serialization boundary.

The reference prototype exercises selected
transaction ordering and revocation scenarios.

Production security approval is not granted.
