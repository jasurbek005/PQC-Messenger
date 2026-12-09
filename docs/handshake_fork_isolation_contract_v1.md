# Fork Isolation Security Contract v1

Status: ACCEPTED within Linux research scope
Gate: G04
Scope: Linux research runtime
Baseline: 254a693a029055cb9fe26b90d24a418c4f5f89f5

## 1. Purpose

Preserve process ownership, resource isolation,
and parent lifecycle integrity across supported
Python process creation boundaries.

## 2. Security requirements

FI-001: Process identity isolation.

FI-002: Inherited process lock descriptor closure
at supported quiescent boundaries.

FI-003: Inherited database descriptor closure
at supported quiescent boundaries.

FI-004: Parent ownership preservation.

FI-005: Inherited authority rejection.

FI-006: Inherited operation admission rejection.

FI-007: Child registry mutex replacement.

FI-008: Child weak and strong registry reset.

FI-009: Independent child ownership availability
for independently owned resources.

FI-010: Independent process lock exclusion.

FI-011: Descriptor number reuse safety.

FI-012: Exec descriptor inheritance protection.

FI-013: Multiple inherited owner isolation.

FI-014: Fail-closed termination when active managed
resources prevent safe child isolation.

FI-015: Fail-closed termination at verified
non-quiescent acquisition boundaries.

FI-016: Fail-closed termination during managed
cleanup, including post-retention cleanup.

FI-017: Acquisition failure cleanup isolation.

FI-018: Sticky failure-state isolation.

FI-019: Parent lifecycle and resource preservation.

FI-020: Research scope and Android isolation.

## 3. Supported scope

Controlled Python os.fork at quiescent
ownership lifecycle boundaries.

Selected non-quiescent callback boundaries
are covered by rejection verification.

## 4. Unsupported scope

- Concurrent fork and lifecycle operations.
- Native fork.
- Duplicated ownership descriptors.
- Arbitrary instruction-level interruption.
- Automatic orphan recovery.
- Production Android process isolation.

## 5. G04-F01 correction

Finding:
Post-retention normal cleanup policy gap.

Correction:
Include cleanup lifecycle state in the
database ownership fork isolation guard.

Correction commit:
254a693a029055cb9fe26b90d24a418c4f5f89f5

Targeted regression: 46/46 PASS.

Direct security retest: 2/2 PASS.

Parent ownership corruption was not observed.
An authority bypass was not established.

G04-F01: corrected and runtime-verified within research scope.
Source-mutation sensitivity remains unverified.

## 6. Verification limitations

Q01:
Exact FAILED acquisition phase runtime
verification before guard reset: PASS.

Q02:
Post-retention normal cleanup direct retest PASS.

Q03:
Post-retention acquisition cleanup direct retest PASS.

Individual descriptor closure inside fatal
children is not certified.

Exact FAILED phase runtime evidence is provided
by the permanent FAILED phase regression.

## 7. Acceptance requirements

- Permanent regression coverage.
- Requirement-to-test traceability.
- Negative-control sensitivity.
- Extended regression.
- Exact full-regression inventory preservation.
- Source and descriptor preservation.
- Android isolation.
- Explicit disposition of remaining limitations.

## 8. Current decision

G01: ACCEPTED within Linux research scope.
G02: ACCEPTED within Linux research scope.
G03: ACCEPTED within Linux research scope.
G04: ACCEPTED within Linux research scope.
G05: OPEN.
G06: OPEN.

B2: NOT ACCEPTED.
CC-009: OPEN.

Android production integration: NOT AUTHORIZED.
Automatic orphan recovery: NOT AUTHORIZED.

This acceptance does not authorize production use.

Acceptance record:
handshake_fork_isolation_acceptance_v1.md
