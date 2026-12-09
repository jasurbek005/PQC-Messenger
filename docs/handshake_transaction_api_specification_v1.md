# Managed Transaction API Specification v1

Status: PROPOSED
Gate: B3
Stage: IP-001-B
Scope: Linux host research only

## 1. Public interface

ManagedConnection:

    begin_read(self) -> ManagedTransaction

    begin_write(self) -> ManagedTransaction

ManagedTransaction:

    read(self, operation, parameters=())

    write(self, operation, parameters=())

    commit(self) -> None

    rollback(self) -> None

Read-only properties:

    state -> TransactionState

    mode -> TransactionMode

Exact operation argument and result types depend
on the IP-002 controlled operation catalog.

## 2. Transaction modes

TransactionMode:

    READ
    WRITE

Mode cannot change during a transaction lifetime.

Read operations may be permitted in both modes
according to the approved operation catalog.

Write operations require WRITE mode.

## 3. Transaction states

TransactionState:

    NEW
    BEGINNING
    ACTIVE
    COMMITTING
    ROLLING_BACK
    COMMITTED
    ROLLED_BACK
    REJECTED
    FAILED_UNCERTAIN

Preserve the 13 transitions defined by the
existing transaction lifecycle design.

Terminal resources cannot be reused.

## 4. Construction boundary

Transaction construction is controlled by the
authorized managed connection.

Direct object construction does not create
database authority.

No public raw SQLite resource is returned.

At most one transaction per connection may
be active or transitional.

## 5. Public method requirements

begin_read:

    Requires an open authorized connection.
    Returns an active READ transaction only
    after verified admission.

begin_write:

    Requires an open authorized connection.
    Returns an active WRITE transaction only
    after verified admission.

read:

    Requires an active transaction.
    Accepts only approved read operations.
    Returns validated materialized data.

write:

    Requires an active WRITE transaction.
    Accepts only approved write operations.
    Any returned result remains provisional
    until verified commit.

commit:

    Requires an active transaction.
    Returns only after verified completion.
    Does not imply success on an exception.

rollback:

    Requires an eligible bound transaction.
    Uses separately authorized cleanup.
    Does not reopen normal admission.

state and mode:

    Read-only diagnostics.
    Preserve process and thread boundaries.
    Do not convey lifecycle authority.

## 6. Exception classification

Candidate public exception classes:

    ManagedTransactionError
    ManagedTransactionBusy
    ManagedTransactionStateError
    ManagedTransactionOperationError
    ManagedTransactionUncertainError

Exception classification must distinguish:

    Verified pre-effect rejection.
    Invalid lifecycle state.
    Conflicting operation.
    Controlled operation failure.
    Uncertain transaction outcome.

Existing ownership and connection errors must
retain their accepted semantics.

Exceptions must preserve relevant failure
information without exposing sensitive data.

## 7. Resource ownership

DatabaseOwnership remains the exclusive database
ownership authority.

ManagedConnection remains the owner of the
underlying SQLite connection.

ManagedTransaction is a subordinate resource.

The owner-side transaction tracking boundary
must preserve exact parent-child associations
and the accepted B2 ownership guarantees.

## 8. Internal integration requirements

Dedicated internal transaction lifecycle
interfaces must cover:

    Resource registration.
    Operation admission.
    Resource validation.
    Authorized cleanup.
    Verified operation retirement.
    Failure retention.

Internal signatures and their effective authority
parameters must be reviewed together with the
existing serialization decorators.

These interfaces are not caller-facing APIs.

## 9. Compatibility policy

Preserve existing public interfaces of:

    DatabaseOwnership
    ProcessOwnership
    ManagedConnection
    OperationLifecycle
    DurableStore

DurableStore remains an unmanaged research fixture.

No automatic fallback to unmanaged access.

## 10. Excluded functionality

Arbitrary SQL execution.
Public raw SQLite connections.
Public raw SQLite cursors.
Nested transactions.
Savepoints.
Automatic transaction replay.
Automatic orphan recovery.
Coordinator integration.
Production Android integration.

## 11. Remaining implementation preparation

IP-002:

    Concrete operation catalog and result types.

IP-003:

    Schema verification and configuration policy.

IP-004:

    Permanent regression requirements.

Exact internal integration signatures and
implementation file scope remain subject
to readiness review.

## 12. Acceptance boundary

Public API specification: PROPOSED.

Internal integration specification: PENDING.

Implementation authorization: NOT GRANTED.

Historical regression: 1337/1337 PASS.

New runtime verification: NOT ESTABLISHED.

B2: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

B3: OPEN.

CC-009: OPEN.

Production: NOT AUTHORIZED.
