# Managed Transaction Internal API Contract v1

Status: PROPOSED
Gate: B3
Stage: IP-001-C2
Scope: Linux host research only

## 1. Purpose

Define internal responsibilities for managed
transaction ownership while preserving the
accepted B2 connection ownership boundary.

## 2. Internal obligations

### IA-001: Resource registration

Transaction resources require explicit tracking
under their authorized parent connection.

Registration must precede transaction effects.

### IA-002: Operation admission

Normal transaction operations require valid
ownership, connection and lifecycle state.

Admission must preserve existing ownership
serialization.

### IA-003: Resource validation

Validate transaction identity, parent resource,
mode and lifecycle consistency.

Preserve process and thread isolation.

### IA-004: Cleanup authorization

Cleanup authorization remains distinct from
normal operation admission.

Cleanup does not restore invalidated authority.

### IA-005: Resource retirement

Retirement requires verified transaction
completion and required resource cleanup.

Do not publish successful completion while
required verification remains unresolved.

### IA-006: Failure handling

Uncertain transaction outcomes require a
fail-closed disposition.

Preserve relevant resource and failure evidence.

Do not automatically repeat uncertain operations.

## 3. Compatibility

Preserve existing B2 interfaces and guarantees.

DurableStore remains an unmanaged research
fixture.

No automatic fallback to unmanaged access.

## 4. Implementation restrictions

No unrestricted SQL interface.
No raw SQLite connection or cursor exposure.
No implicit transaction replay.
No automatic orphan recovery.
No production Android integration.

Concrete internal signatures, operation catalog,
schema policy and permanent test inventory require
implementation readiness review.

## 5. Acceptance boundary

Internal API obligations: PROPOSED.

Runtime verification: NOT ESTABLISHED.

Implementation patch: NOT AUTHORIZED.

Historical regression: 1337/1337 PASS.

B2: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

B3: OPEN.

CC-009: OPEN.

Production: NOT AUTHORIZED.
