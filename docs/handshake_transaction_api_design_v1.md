# Managed Transaction API and Resource Binding Design v1

Status: PROPOSED
Gate: B3
Stage: B3-B3-C
Scope: Linux host research only

## 1. Design purpose

Define a restricted transaction interface layered
over the accepted managed connection boundary.

Preserve the existing transaction security contract
and proposed lifecycle state machine.

This document does not authorize implementation.

## 2. Proposed public interface

Candidate connection methods:

begin_read()
begin_write()

Candidate transaction methods:

read(operation, parameters)
write(operation, parameters)
commit()
rollback()

Candidate diagnostic property:

state

These are conceptual signatures.

Exact Python types, authority parameters and exception
classes require source-level integration review.

The transaction object must not expose the raw
SQLite connection, cursor or operation tokens.

## 3. Transaction construction

Transaction construction is controlled by the
authorized managed connection.

A separately constructed transaction object
must not acquire database authority.

A transaction object must not be reusable
after reaching a terminal state.

Caller-provided transaction identifiers must not
establish resource authority.

## 4. Exact resource binding

The proposed binding contains:

- exact database owner;
- exact managed connection;
- exact runtime authority;
- exact transaction resource;
- exact connection token;
- exact transaction token;
- originating process identity;
- originating thread identity;
- transaction mode;
- transaction lifecycle phase.

Authority validation uses exact identity rather
than caller-controlled equality.

Numeric sequence values alone are insufficient
to establish resource authority.

## 5. Owner-side binding requirements

The owner maintains transaction resource tracking
independently of caller-visible transaction state.

A transaction binding must refer to a retained
and authorized managed connection.

At most one transaction binding is permitted
per managed connection.

Transaction tracking must prevent premature
connection cleanup and database ownership release.

Owner-side validation must preserve the existing
lock ordering and fork isolation boundaries.

## 6. Token admission and retirement

Transaction token issuance requires the exact
registered transaction resource.

Token issuance must precede transaction-specific
SQLite effects.

Generic lifecycle APIs must not create, validate
or retire resource-bound transaction tokens as
ordinary unbound operation tokens.

Retirement requires verified transaction completion,
cursor cleanup and configuration restoration.

A retirement exception must not be treated as
proof that the token remains active or inactive.

Retain independent resource evidence when
retirement effects are uncertain.

## 7. Operation catalog

Callers select predefined operation identifiers,
not SQL strings.

Each catalog entry defines:

- permitted transaction mode;
- fixed internal SQL statement;
- parameter count;
- parameter type and size constraints;
- result representation;
- expected transaction behavior.

Catalog definitions must not be caller-modifiable
through the managed public interface.

SQL identifiers and statement structure must not
be assembled from untrusted caller input.

The concrete catalog requires source-derived
schema and persistence review.

## 8. Parameter and result containment

Validate parameters before SQLite execution.

Use bound SQLite parameters for data values.

Reject unsupported parameter types rather than
invoking arbitrary caller-defined conversion hooks.

Return only materialized and validated values.

Do not return SQLite cursors, connections,
lazy iterators or callable database capabilities.

Close acquired cursors before publishing results.

Write results remain provisional until verified
transaction commit.

## 9. Read transaction interface

Read operations require an active read transaction
and a permitted read catalog entry.

Write operations are rejected before execution.

Enable and verify query_only under tracked
transaction admission.

Restore and verify the prior permitted
configuration during verified completion.

query_only is a supporting control rather than
the sole authorization mechanism.

## 10. Write transaction interface

Write operations require an active write transaction
and a permitted write catalog entry.

Transaction control statements remain internal.

Reject arbitrary SQL, scripts, savepoints and
caller-directed configuration changes.

Schema operations require separate internal
authorization within a managed write transaction.

## 11. Cleanup authorization

New operation admission and cleanup authorization
must be distinct.

Cleanup requires exact transaction resource binding.

Cleanup authorization must not reopen normal
operation admission.

Verified rollback and retirement may proceed only
through explicitly authorized cleanup paths.

Uncertain effects must preserve ownership retention.

Do not retry uncertain cleanup blindly.

## 12. Failure classification

Proposed failure categories:

- verified pre-effect rejection;
- operation failure with known active transaction;
- verified rollback;
- verified commit;
- uncertain transaction outcome;
- uncertain cursor or configuration cleanup;
- uncertain token retirement;
- lifecycle consistency failure.

A commit exception must never be represented
as a verified rollback.

Unknown effects require the proposed sticky
FAILED_UNCERTAIN disposition.

Exception handling must preserve the primary
failure and relevant cleanup evidence.

## 13. Connection closure and reentrancy

Reject ordinary connection closure while a
transaction is active or transitional.

Reject nested transaction admission.

Reject stale transaction operations.

Preserve process and thread checks before
resource mutex acquisition.

Use explicit operation guards to prevent
same-thread reentrant lifecycle transitions.

Do not introduce reverse lock acquisition.

## 14. Schema integration

Managed schema initialization uses a fixed ordered
sequence of reviewed internal schema statements.

Schema initialization must occur inside an
authorized managed write transaction.

Do not expose unrestricted executescript.

Preserve existing table definitions, indexes,
constraints and replay protection semantics.

Journal mode changes require a separately reviewed
configuration phase outside active transactions.

Concrete schema equivalence remains pending.

## 15. Legacy boundary

DurableStore remains an unmanaged research fixture.

Managed interfaces must not automatically delegate
to unmanaged connection creation or transaction APIs.

Existing compatibility fixtures remain unchanged.

No coordinator or recovery integration is
authorized by this document.

## 16. API design decision inventory

API-001: PROPOSED - connection-controlled admission.
API-002: PROPOSED - exact resource identity binding.
API-003: PROPOSED - dedicated transaction token policy.
API-004: PROPOSED - fixed internal operation catalog.
API-005: PROPOSED - validated materialized results.
API-006: PROPOSED - layered read-only enforcement.
API-007: PROPOSED - distinct cleanup authorization.
API-008: PROPOSED - sticky uncertain failure retention.
API-009: PROPOSED - active transaction close rejection.
API-010: PROPOSED - controlled schema initialization.
API-011: PROPOSED - legacy interface separation.
API-012: PROPOSED - context and reentrancy preservation.

## 17. Contract traceability

| Decision | Requirements |
|---|---|
| API-001 | TX-001, TX-003, TX-006 |
| API-002 | TX-002, TX-013 |
| API-003 | TX-003, TX-011 |
| API-004 | TX-004, TX-005, TX-015 |
| API-005 | TX-009, TX-010 |
| API-006 | TX-004, TX-020 |
| API-007 | TX-008, TX-011 |
| API-008 | TX-007, TX-013, TX-018 |
| API-009 | TX-012 |
| API-010 | TX-014, TX-015 |
| API-011 | TX-019 |
| API-012 | TX-016, TX-017 |

Preservation requirements: TX-021, TX-022.

Traceability indicates proposed design coverage,
not verified requirement satisfaction.

## 18. Required implementation preparation

Before implementation:

- inspect exact owner-side lifecycle methods;
- identify all generic token entry points;
- establish transaction binding invariants;
- establish failure-latch propagation;
- review cleanup authorization and lock ordering;
- derive the concrete schema statement catalog;
- define exact API signatures;
- define permanent test expectations;
- establish an implementation checkpoint.

Source-level feasibility review remains required.

## 19. Acceptance boundary

G01-G06 remain accepted within Linux research scope.
B2 remains accepted within Linux research scope.

B3 remains OPEN.
B4-B7 remain not accepted.

CC-009 remains OPEN.
SI-015 remains limited evidence.
SI-016 remains a documented limitation.

No production Android changes are authorized.

No automatic orphan recovery is authorized.

Implementation and runtime verification remain
pending.

This design does not establish arbitrary Python
isolation, physical power-loss certification or
complete managed runtime security.
