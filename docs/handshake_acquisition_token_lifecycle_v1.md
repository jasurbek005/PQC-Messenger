# Acquisition and Token Lifecycle Contract v1

Status: DRAFT - IMPLEMENTATION NOT VERIFIED
Stage: F10-D5F2D4-B2-R2E2C-5A2
Scope: Linux host research only
CC-009: OPEN

## 1. Objective

Prevent cross-resource token retirement, reentrant
acquisition admission, and unsafe ownership release
after uncertain SQLite acquisition.

This contract supplements MRT-001 through MRT-016
and RR-001 through RR-018.

## 2. Security invariants

### ATL-001: Exact identity

Managed resource operations require exact owner,
resource, authority and process identity.

### ATL-002: Resource-bound token

Each managed connection token must be associated
with its exact retained resource.

### ATL-003: Token uniqueness

A managed resource must not acquire multiple
active connection tokens.

Token association must use exact object identity.

### ATL-004: Generic API isolation

Generic operation APIs must not retire or otherwise
bypass resource-bound token restrictions.

### ATL-005: Cleanup authorization

Bound token retirement requires the exact resource
and its authorized cleanup boundary.

Cross-resource and premature retirement are rejected
without lifecycle mutation.

### ATL-006: Closure ordering

Successful underlying SQLite closure, or verified
absence of acquisition, must precede token retirement.

Verified token retirement must precede retention
release.

### ATL-007: Acquisition guard

An owner-scoped acquisition boundary must exist
before retention, token acquisition and SQLite
creation.

It must remain effective until successful admission
or verified failure handling.

### ATL-008: Reentrant isolation

Unrelated operation admission, nested acquisition,
ownership release and unrelated cleanup must not
enter an active acquisition boundary.

Internal acquisition operations require exact
resource authorization and valid lifecycle phase.

### ATL-009: Concurrent isolation

Acquisition, cleanup, admission and ownership
release must be serialized.

Failure state must be established before competing
operations can proceed.

### ATL-010: Acquisition uncertainty

An exception type alone does not prove absence
of resource acquisition.

Uncertain SQLite acquisition must fail closed.

No ownership release is permitted on the basis
of an unknown acquisition outcome.

### ATL-011: Failure retention

Uncertain acquisition, token retirement or cleanup
must preserve outstanding resource obligations.

Known resources must remain strongly retained.

Unknown resource outcomes must remain represented
by sticky failure obligations.

### ATL-012: Healthy drain

Failure of one managed resource must not prevent
authorized cleanup of other healthy resources.

Healthy cleanup must not clear owner failure state.

### ATL-013: Sticky failure

No automatic retry, reset, recovery or ownership
release is permitted after uncertain resource
cleanup or acquisition.

Zero active tokens alone do not prove quiescence.

### ATL-014: Compatibility boundary

Existing standalone and legacy research operation
APIs may remain available.

Legacy tokens must not be confused with
resource-bound managed connection tokens.

No managed path may silently downgrade.

### ATL-015: Scope isolation

This contract applies to cooperating Linux host
research callers.

It is not a sandbox against arbitrary Python code.

Existing process and fork isolation requirements
remain mandatory.

Arbitrary asynchronous interruption and native
concurrent fork require separate review.

No production Android integration is authorized.

## 3. Proposed API boundary

Existing generic operation APIs remain available
for compatible unbound operation tokens.

Managed connection acquisition, validation and
retirement require resource-bound authorization.

Exact signatures require implementation review.

Generic cleanup guards cannot authorize bound
token retirement.

## 4. Failure policy

Uncertain acquisition: preserve obligations and
latch owner failure.

Known SQLite resource: attempt authorized cleanup
only under the applicable lifecycle contract.

Verified successful cleanup: retire the exact token
before releasing retention.

Rejected unauthorized operations must not mutate
resource or lifecycle state.

## 5. Required verification

- Exact resource-token binding.
- Duplicate bound token rejection.
- Generic retirement rejection.
- Cross-resource retirement rejection.
- Premature retirement rejection.
- Wrong owner and authority rejection.
- Reentrant admission during acquisition.
- Concurrent admission during acquisition.
- Nested acquisition and cleanup rejection.
- SQLite exception before acquisition.
- SQLite exception after acquisition.
- Token acquisition failure before and after effect.
- Token retirement failure before and after effect.
- Healthy resource drain after owner failure.
- Sticky failure and retention preservation.
- Standalone and legacy API compatibility.
- Fork isolation and descriptor regression.
- Full handshake regression.

## 6. Gate status

Contract: DRAFT
Implementation: NOT VERIFIED
B2: NOT PASSED
CC-009: OPEN
Automatic orphan recovery: NOT AUTHORIZED
Production Android: BLOCKED
