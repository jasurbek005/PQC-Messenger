# Managed Acquisition Guard Contract v1

Status: ACCEPTED within Linux research scope
Stage: R2E2C-5B3B
Scope: Linux host research model only
Baseline: 77e1def
G01: ACCEPTED within research scope
G02: ACCEPTED within research scope
G03: ACCEPTED within research scope
B2: NOT ACCEPTED
CC-009: OPEN
Android production integration: NOT AUTHORIZED
Automatic orphan recovery: NOT AUTHORIZED

## 1. Objective

Prevent reentrant admission and ownership lifecycle
interference during managed SQLite acquisition.

A reentrant mutex alone does not prevent same-thread
callbacks from entering ownership operations.

This contract extends the MRT, RR and ATL contracts.
It does not replace their existing invariants.

## 2. Threat and trust boundaries

The model covers cooperating processes, trusted runtime
components, accidental reentrancy and injected failures.

Authority and resource identity checks are API discipline,
not a sandbox against arbitrary in-process Python code.

Malicious native code, arbitrary memory mutation,
uncontrolled native fork and asynchronous interruption
at arbitrary instructions require separate review.

## 3. Security invariants

### AG-001: Exact acquisition identity

An active acquisition boundary belongs to exactly one
managed resource under the correct ownership authority.

A foreign resource cannot inherit that boundary.

### AG-002: Guard ordering

The acquisition boundary must become active before
resource retention, token issuance or SQLite acquisition.

Guard activation must not introduce an unprotected
reentrant admission interval.

### AG-003: Worker admission exclusion

Generic WORKER admission must be rejected while an
acquisition boundary is active.

### AG-004: Transaction admission exclusion

Generic TRANSACTION admission must be rejected while an
acquisition boundary is active.

### AG-005: Connection admission exclusion

Generic CONNECTION admission and foreign managed
connection admission must be rejected.

Only the exact acquisition resource may obtain its
single authorized bound CONNECTION token.

### AG-006: Ownership release exclusion

Ownership release must be rejected throughout acquisition,
including before retention and after internal effects.

An empty token registry is not sufficient for release.

### AG-007: Nested acquisition exclusion

Nested acquisition must be rejected without replacing
or clearing the existing acquisition boundary.

A rejected nested attempt must not poison a healthy owner.

### AG-008: Foreign cleanup exclusion

Cleanup of another managed resource must be rejected
during acquisition.

A rejected cleanup attempt must preserve the foreign
resource's original state, token and retention.

### AG-009: Internal acquisition authority

Internal acquisition operations require the correct
authority, exact resource identity and valid phase.

Resource identity alone must not authorize arbitrary
reentrant calls or duplicate effects.

### AG-010: Token validation isolation

Internal validation must use the exact token bound
to the active acquisition resource.

Generic or foreign token validation and retirement must
not bypass acquisition restrictions.

### AG-011: Acquisition-to-cleanup transition

Known-handle initialization failure may transition into
cleanup of the exact acquisition resource.

The transition must preserve exclusion without an
externally observable unguarded admission interval.

Foreign cleanup remains prohibited.

### AG-012: Uncertain acquisition failure

An exception from SQLite acquisition without a returned
handle must conservatively latch ownership failure.

Existing retention and issued tokens must be preserved.

The original acquisition exception must remain observable.

No automatic retry or ownership release is authorized.

### AG-013: Rejection atomicity

Rejected operations must not mutate unrelated resources,
retirement registries, ownership state or guard identity.

Rejection before effects must be distinguished from
uncertainty after possible effects.

### AG-014: Guard completion

Successful acquisition must publish OPEN only after
required initialization and token validation.

Guard completion must not expose a partially initialized
resource as an admitted connection.

The guard must not remain stale after successful completion.

Exceptional completion must preserve fail-closed state
where effects cannot be verified.

### AG-015: Previous invariant preservation

All accepted G01 and G02 research invariants remain
mandatory, including exact token binding, sticky failure,
strong retention and healthy resource cleanup.

### AG-016: Lock ordering and process isolation

Existing lock ordering must be preserved.

Process identity checks must precede inherited mutex use.

No new lock-order inversion or callback deadlock may
be introduced.

Acquisition-time fork behavior requires explicit review.

### AG-017: Compatibility boundary

Existing standalone ownership semantics remain supported.

Managed acquisition restrictions must not silently
weaken standalone or managed authority checks.

### AG-018: Production isolation

Android production sources must remain unchanged.

This contract does not authorize automatic orphan
recovery or closure of CC-009.

## 4. Operation policy

During active acquisition:

- Generic operation admission: DENY.
- Ownership release: DENY.
- Nested acquisition: DENY.
- Foreign managed resource retention: DENY.
- Foreign managed token issuance: DENY.
- Foreign token retirement: DENY.
- Generic cleanup boundary entry: DENY.
- Foreign resource cleanup: DENY.
- Exact internal retention: phase restricted.
- Exact internal token issuance: one-shot.
- Exact internal token validation: phase restricted.
- Exact known-handle cleanup: controlled transition.
- Uncertain failure: latch and preserve.

Public ownership validation and internal validation
must be distinguished during implementation design.

Failure reporting must not provide a generic bypass
of resource identity or phase restrictions.

## 5. Conceptual lifecycle

IDLE
  -> ACQUIRING(resource)

ACQUIRING(resource)
  -> successful initialization
  -> OPEN publication
  -> IDLE

ACQUIRING(resource)
  -> known-handle failure
  -> CLEANING(resource)
  -> verified cleanup
  -> IDLE

ACQUIRING(resource)
  -> uncertain effect
  -> sticky ownership CLEANUP_FAILED

CLEANING(resource)
  -> uncertain cleanup
  -> sticky ownership CLEANUP_FAILED

These are conceptual boundary phases, not a final
implementation enum or API specification.

Clearing a transient guard must never clear a sticky
ownership failure.

## 6. Required verification

AG-T01: Reentrant WORKER admission rejection.
AG-T02: Reentrant TRANSACTION admission rejection.
AG-T03: Reentrant CONNECTION admission rejection.
AG-T04: Reentrant ownership release rejection.
AG-T05: Nested acquisition rejection.
AG-T06: Foreign cleanup rejection without poisoning.
AG-T07: Foreign retention and token issuance rejection.
AG-T08: Generic and foreign token retirement rejection.
AG-T09: Exact acquisition identity and phase validation.
AG-T10: Known-handle failure cleanup transition.
AG-T11: Uncertain acquisition failure preservation.
AG-T12: Guard reset after successful acquisition.
AG-T13: Concurrent admission and release serialization.
AG-T14: Rejection before initial retention.
AG-T15: Existing G01 and G02 regression preservation.
AG-T16: Standalone compatibility.
AG-T17: Process and fork isolation review.
AG-T18: Android source isolation.

This inventory defines verification objectives, not a
fixed number of unittest methods.

## 7. Acceptance gates

5B3A: Source audit.
5B3B: Security contract.
5B3C: Implementation design and call-site audit.
5B3D: Core implementation.
5B3E: Adversarial probes.
5B3F: Permanent security tests.
5B3G: Extended regression.
5B3H: Full regression.
5B3I: Final acceptance review.

No gate may be accepted solely because this document
exists or because its structural checks pass.

G03 is accepted within the Linux host research scope.
See handshake_acquisition_guard_acceptance_v1.md
for evidence, limitations and deferred security work.
