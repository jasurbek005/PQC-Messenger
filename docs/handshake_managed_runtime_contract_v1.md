# Managed Handshake Runtime Contract v1

Status: DRAFT
Stage: F10-D5F2D4-B1
Scope: Linux host research model only
Baseline: de23cdf
CC-009: OPEN

## 1. Objective

Integrate database ownership with SQLite resource
management, handshake coordinators, worker lifecycle,
shutdown and recovery admission.

This contract does not authorize Android integration
or automatic orphan recovery.

## 2. Security invariants

### MRT-001: Exclusive ownership

Managed database access requires valid exclusive
DatabaseOwnership for the exact database identity.

### MRT-002: Bootstrap ordering

Database ownership must be acquired before SQLite
connection creation or schema initialization.

### MRT-003: Runtime authority

A single managed runtime controls database ownership,
resource admission and coordinator lifecycle.

Delegated lifecycle operations must not allow
independent ownership release.

### MRT-004: Connection lifetime

A connection operation token must exist before
SQLite connection creation.

The token remains active until successful closure
of the underlying connection.

### MRT-005: Initialization failure

Connection initialization failures require verified
resource cleanup.

Uncertain cleanup must block ownership release.

### MRT-006: Transaction lifetime

Explicit read and write transactions require
tracked transaction lifetime.

Schema initialization and executescript behavior
must be covered by the resource contract.

### MRT-007: Worker lifetime

Worker tokens remain active until worker execution,
resource cleanup and required registry transitions
are complete.

Cancellation requests alone do not prove completion.

### MRT-008: Admission atomicity

Runtime state validation and operation admission
must be serialized against shutdown and recovery.

### MRT-009: Recovery isolation

Recovery requires exclusive ownership and verified
quiescence of all relevant runtime resources.

An empty local registry alone is insufficient.

### MRT-010: Fail closed

Identity mismatch, cleanup uncertainty or lifecycle
inconsistency must block new managed operations.

No automatic fallback to unmanaged access.

### MRT-011: Shutdown

Shutdown disables new admission before draining.

Ownership release requires verified resource cleanup.

Do not wait for workers while holding locks required
by those workers.

### MRT-012: Fork isolation

Inherited managed runtime resources must not authorize
child-process operations.

Inherited SQLite connections are unsupported.

### MRT-013: Replay preservation

Recovery must preserve replay tombstones and respect
existing installation intent and session contracts.

### MRT-014: Compatibility boundary

Existing unmanaged research APIs may remain available
for legacy regression fixtures.

They must not be represented as managed access.

Managed paths must never silently downgrade.

Concurrent unmanaged access to a managed database
is outside the cooperating-process security contract.

### MRT-015: Raw resource exposure

Managed resource interfaces must prevent accidental
escape of untracked connections, cursors and
transaction capabilities.

This is an API discipline boundary, not a sandbox
against arbitrary Python execution.

### MRT-016: Production isolation

No production Android source changes are authorized.

CC-009 remains OPEN.

## 3. Proposed runtime states

NEW
OWNED
RECOVERING
RUNNING
DRAINING
CLOSED
FAILED

Exact transition guards and cleanup permissions
require separate implementation review.

FAILED does not imply ownership release.

## 4. Required verification

- Exclusive ownership before schema initialization.
- Connection creation and initialization failures.
- Connection close failure and token retention.
- Read and write transaction lifetime.
- Cursor and connection capability escape.
- Concurrent admission and shutdown.
- Active worker shutdown rejection.
- Recovery admission rejection during active work.
- Database identity mismatch.
- Cross-process exclusion.
- Fork isolation.
- DELETE and WAL regression.
- Replay and installation intent preservation.
- Existing regression semantics preserved.

## 5. Implementation gates

B1: API and integration contract.
B2: Connection ownership.
B3: Transaction ownership.
B4: Coordinator and worker ownership.
B5: Runtime shutdown and draining.
B6: Recovery authorization.
B7: Contract security review.

No later gate is considered passed by this document.
