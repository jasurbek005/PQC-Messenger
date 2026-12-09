# Managed Transaction Design Refinement v1

Status: PROPOSED
Gate: B3
Stage: B3-B3-D3
Scope: Linux host research only

Baseline:
9141c4ddb6130083eb4643dd858379b694c6765d

## 1. Purpose

Refine the managed transaction design following
the B3-B3-D2 semantic integration review.

Preserve the accepted B2 connection ownership
boundary and all existing security requirements.

This document does not authorize implementation
or production deployment.

## 2. Design decisions

### RD-001: Transaction construction

Only an authorized managed connection may
admit a managed transaction.

Transactions are single-use resources.

Transaction admission requires an open connection
and valid database ownership.

Direct construction must not confer authority.

Traceability: IR-001, TX-001, TX-003, TX-006.

### RD-002: Exact resource binding

Every transaction must retain an exact association
with its parent connection and database owner.

At most one active or transitional transaction
is permitted per connection.

Resource tracking must remain independent of
caller-visible state.

Traceability: IR-002, TX-002, TX-013.

### RD-003: Transaction token management

Transaction operation tokens require dedicated,
resource-bound lifecycle management.

Transaction admission must precede SQLite effects.

Normal completion requires verified transaction
completion and resource cleanup.

Existing connection token guarantees must remain
unchanged.

Exact internal API signatures require a separate
implementation readiness review.

Traceability: IR-003, TX-003, TX-011.

### RD-004: Failure retention

Uncertain transaction outcomes must prevent
unsafe resource release.

Preserve relevant resource and failure evidence.

A transaction completion exception must not be
treated as proof of either commit or rollback.

Do not automatically retry uncertain operations.

Traceability: IR-004, TX-007, TX-013, TX-018.

### RD-005: Cleanup authorization

Normal work admission and resource cleanup
require distinct authorization boundaries.

Verified rollback must not reopen invalidated
operation admission.

Cleanup must preserve the primary failure and
relevant cleanup evidence.

Successful retirement requires verified completion
and restoration of required configuration.

Traceability: IR-005, TX-008, TX-011.

### RD-006: Serialization and reentrancy

Preserve the accepted resource lock ordering.

Reject conflicting transaction admission and
connection closure while transaction resources
remain active or uncertain.

Explicit operation guards supplement mutexes.

No reverse lock acquisition is authorized.

Traceability: IR-006, TX-012, TX-017.

### RD-007: Context isolation

Preserve process and thread identity validation.

Context validation precedes resource mutex
acquisition.

Inherited SQLite resource access remains
unsupported.

Existing nonquiescent fork restrictions remain.

Traceability: IR-007, TX-016, TX-017.

### RD-008: Restricted operation catalog

Managed operations use predefined identifiers
and internally controlled statements.

Do not expose unrestricted SQL, raw cursors,
raw connections or script execution.

Reads required by a write transaction must
remain inside the same transaction.

Preserve existing trust and replay semantics.

Parameters and materialized results require
explicit validation.

Write results are provisional until verified
transaction completion.

The concrete catalog remains a separate
implementation preparation deliverable.

Traceability: IR-008, TX-004, TX-005,
TX-009, TX-010, TX-015.

### RD-009: Schema equivalence

Managed schema initialization must preserve
existing tables, indexes and constraints.

Verify existing schema compatibility rather than
assuming successful creation proves equivalence.

Use controlled internal schema operations.

Preserve atomic initialization and required
database configuration.

Journal configuration policy must remain
separate from active transaction execution.

Concrete schema verification remains pending.

Traceability: IR-009, TX-014, TX-015, TX-020.

### RD-010: Regression requirements

Preserve the historical 1337-test inventory.

Add permanent transaction-specific tests before
formal B3 acceptance.

Cover successful transaction completion,
rollback, resource containment, isolation,
schema preservation and failure handling.

Include DELETE and WAL research configurations.

No regression success is claimed by this
design document.

Traceability: IR-010, TX-021, TX-022.

## 3. Preservation requirements

The existing B2 acceptance boundary remains
unchanged.

DurableStore remains an unmanaged research fixture.

No automatic unmanaged fallback is authorized.

No coordinator integration is authorized.

No automatic orphan recovery is authorized.

## 4. Remaining implementation decisions

- Exact public and internal API signatures.
- Concrete operation catalog.
- Schema equivalence verification policy.
- Permanent test inventory.
- Implementation file scope.
- Implementation checkpoint and rollback policy.

All require review before implementation.

## 5. Acceptance boundary

G01-G06: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

B2: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

B3: OPEN.

B4-B7: NOT ACCEPTED.

CC-009: OPEN.

SI-015: LIMITED EVIDENCE.

SI-016: DOCUMENTED LIMITATION.

Production: NOT AUTHORIZED.

Automatic orphan recovery: NOT AUTHORIZED.
