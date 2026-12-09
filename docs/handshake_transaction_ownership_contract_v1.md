# Handshake Transaction Ownership Contract v1

Status: DRAFT

Gate: B3 - Transaction Ownership

Scope: Linux host research model only.

Baseline: 9141c4ddb6130083eb4643dd858379b694c6765d

## 1. Purpose

Define tracked transaction ownership for managed SQLite
resources without weakening the accepted B2 connection
ownership boundary.

This contract does not establish implementation correctness
or formal B3 acceptance.

## 2. Security requirements

### TX-001: Ownership prerequisite

Every managed transaction requires valid database ownership
and an open, authorized managed connection.

### TX-002: Exact resource binding

Transaction authority must be bound to the exact owner,
connection, transaction resource and operation identity.

### TX-003: Admission ordering

Transaction tracking must be established before an explicit
SQLite transaction begins.

Uncertain admission effects must prevent unsafe release.

### TX-004: Read transaction lifetime

Explicit read transactions require tracked lifetime,
verified completion and controlled result materialization.

Read-only behavior must be defined and verified before
the interface is accepted.

### TX-005: Write transaction lifetime

Explicit write transactions require tracked lifetime
from admission through verified completion or cleanup.

### TX-006: Exclusive transaction boundary

A connection must not admit conflicting transaction
lifetimes.

Nested transactions and savepoints are unsupported
unless separately specified and verified.

### TX-007: Commit completion

Successful commit must not be reported before SQLite
completion and the required lifecycle checks.

Commit exceptions must not be interpreted as proof
that no durable effects occurred.

### TX-008: Rollback completion

Rollback must complete before transaction retirement.

Rollback failure or uncertain effects require
a fail-closed disposition.

### TX-009: Cursor containment

Raw SQLite cursors must not escape managed interfaces.

Cursor lifetime must remain within its authorized
connection and transaction boundaries.

### TX-010: Connection containment

Managed transaction interfaces must not expose
raw SQLite connections or unrestricted lifecycle
control capabilities.

### TX-011: Transaction retirement

Transaction tracking must remain active until
transaction completion and required cursor cleanup
have been verified.

Uncertain retirement effects must prevent unsafe release.

### TX-012: Connection closure ordering

Connection closure must not silently bypass an active
or uncertain transaction lifecycle.

Closure behavior during active transactions requires
an explicit, verified contract.

### TX-013: Ownership retention

Database ownership must not be released while
managed transaction resources remain active
or cleanup remains uncertain.

### TX-014: Schema bootstrap

Managed schema initialization requires prior
database ownership and managed resource tracking.

Schema changes must have explicitly defined
transaction and failure semantics.

### TX-015: Script execution

Unrestricted executescript access is not authorized
through the managed transaction interface.

Any internal schema script mechanism requires
review of SQLite transaction boundary behavior.

### TX-016: Process and thread isolation

Managed transaction operations must preserve
accepted process and thread identity checks.

Inherited SQLite resources remain unsupported.

### TX-017: Admission and cleanup serialization

Transaction admission, completion and cleanup
must preserve existing ownership serialization.

Reentrant or conflicting lifecycle operations
must not corrupt resource tracking.

### TX-018: Fail-closed behavior

Identity mismatch, inconsistent resource state
or uncertain cleanup must block unsafe managed
operations.

No automatic unmanaged fallback is authorized.

### TX-019: Legacy compatibility

Existing unmanaged research fixtures may remain
available under their existing compatibility scope.

They must not be represented as managed access.

### TX-020: Configuration preservation

Managed transaction operations must preserve
accepted SQLite identity and configuration guarantees.

Transaction interfaces must not silently weaken
foreign key enforcement or synchronous settings.

### TX-021: Regression preservation

Existing accepted security properties and historical
regression inventories must be preserved.

New permanent tests must verify transaction-specific
behavior before B3 acceptance.

### TX-022: Production isolation

Production Android changes are not authorized.

CC-009 remains OPEN.

Automatic orphan recovery is not authorized.

## 3. Candidate lifecycle model

The following states are proposed for design review.

NEW
ADMITTING
ACTIVE
COMMITTING
ROLLING_BACK
COMPLETED
CLEANUP_FAILED

These states are not an implemented state machine.

Exact transitions, exception handling and retirement
ordering require implementation design review.

CLEANUP_FAILED must not authorize unsafe release.

## 4. Proposed interface constraints

The managed interface should return materialized
results rather than raw SQLite resources.

Transaction control remains internal to the
managed lifecycle implementation.

Arbitrary SQL execution is not authorized by
this draft.

Statement admission, result representation,
read-only enforcement and schema integration
require a separate API design decision.

The existing ManagedConnection implementation
must not be weakened merely to expose SQL access.

## 5. Failure review obligations

The implementation design must address:

- Transaction admission failure.
- BEGIN failure.
- Statement execution failure.
- Cursor cleanup failure.
- COMMIT failure and uncertain durable effects.
- ROLLBACK failure.
- Transaction retirement failure.
- Connection closure during an active transaction.
- Ownership release during uncertain cleanup.
- Process and thread identity mismatch.
- Reentrant lifecycle operations.

Successful cleanup and uncertain cleanup must
have distinct dispositions.

Automatic transaction replay is not authorized
following an uncertain commit outcome.

## 6. MRT traceability

| Requirement | B3 obligations |
|---|---|
| MRT-002 | TX-001, TX-014 |
| MRT-006 | TX-003 through TX-008, TX-011, TX-014, TX-015 |
| MRT-010 | TX-007, TX-008, TX-013, TX-018 |
| MRT-012 | TX-016 |
| MRT-014 | TX-019 |
| MRT-015 | TX-002, TX-009, TX-010, TX-012 |
| MRT-016 | TX-022 |

Additional preservation requirements:
TX-017, TX-020 and TX-021.

This mapping is proposed engineering traceability,
not verified requirement satisfaction.

## 7. B3 gap traceability

| Gap | Contract requirements |
|---|---|
| B3-GAP-001 | TX-001, TX-014, TX-015 |
| B3-GAP-002 | TX-003, TX-004, TX-011 |
| B3-GAP-003 | TX-003, TX-005, TX-006, TX-011 |
| B3-GAP-004 | TX-002, TX-009, TX-010 |
| B3-GAP-005 | TX-007, TX-008 |
| B3-GAP-006 | TX-011, TX-012, TX-013, TX-018 |
| B3-GAP-007 | TX-019 |
| B3-GAP-008 | TX-016, TX-017 |

## 8. Security model limitations

The contract applies to cooperating callers
within the Linux host research model.

It does not establish a Python sandbox,
protection against arbitrary in-process modification,
exhaustive concurrency correctness or physical
power-loss certification.

SI-015 remains LIMITED EVIDENCE.

SI-016 remains DOCUMENTED LIMITATION.

## 9. Acceptance boundary

G01-G06: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

B2: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

B3: OPEN.

B4-B7: NOT ACCEPTED.

Complete managed runtime: NOT ACCEPTED.

Implementation design, permanent security tests,
full regression and formal review remain required.

Production: NOT AUTHORIZED.

Automatic orphan recovery: NOT AUTHORIZED.

CC-009: OPEN.
