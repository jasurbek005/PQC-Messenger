# Managed Acquisition Guard Acceptance v1

Decision date: 2026-12-08
Gate: G03
Decision: ACCEPTED within Linux research scope
Stage: R2E2C-5B3I
Reviewed implementation: 28fa51f64c9041229da3d2af859cd24b5761c8db
Contract: handshake_acquisition_guard_v1.md

## 1. Acceptance scope

This decision applies only to the Linux host research
implementation under the documented cooperating-process
and trusted-runtime threat model.

It does not authorize production deployment, arbitrary
native fork, arbitrary asynchronous interruption, or
automatic orphan recovery.

## 2. Verification objectives

| Objective | Result |
|---|---|
| AG-T01: WORKER admission rejection | PASS |
| AG-T02: TRANSACTION admission rejection | PASS |
| AG-T03: CONNECTION admission rejection | PASS |
| AG-T04: Ownership release rejection | PASS |
| AG-T05: Nested acquisition rejection | PASS |
| AG-T06: Foreign cleanup without poisoning | PASS |
| AG-T07: Foreign retention and issuance rejection | PASS |
| AG-T08: Generic and foreign token retirement rejection | PASS |
| AG-T09: Exact identity and phase validation | PASS |
| AG-T10: Known-handle cleanup transition | PASS |
| AG-T11: Uncertain acquisition preservation | PASS |
| AG-T12: Guard reset | PASS |
| AG-T13: Concurrent admission and release serialization | PASS |
| AG-T14: Pre-retention rejection | PASS |
| AG-T15: G01 and G02 preservation | PASS |
| AG-T16: Standalone compatibility | PASS |
| AG-T17: Process and fork isolation review | PASS, scoped |
| AG-T18: Android source isolation | PASS |

The 18 objectives are supported by existing tests,
13 new permanent tests, source review and targeted probes.
They do not represent 18 separate unittest methods.

## 3. Regression evidence

- Total tests: 1295
- Historical tests preserved: 1282
- New acquisition guard tests: 13
- Failures: 0
- Errors: 0
- Skipped: 0
- Expected failures: 0
- Unexpected successes: 0
- Duplicate test identities: 0
- Missing test identities: 0
- Unexpected test identities: 0
- Final runtime: 49.304 seconds
- Python source manifest: 100 files, unchanged
- Parent FD snapshot: exact match, 4 to 4
- Android source isolation: PASS

Normalized inventory SHA256:

9e0e3e36c98bccd0a6d1d37df7e3e4f9b96995e91f0f15eb737e369fa550d6c3

## 4. Adversarial evidence

Pre-retention boundary probes: 9/9 PASS.

Concurrent acquisition admission probes: 3/3 PASS.

Controlled acquisition-time fork probes: 3/3 PASS.

The original-code negative control reproduced an
exception-type mismatch in foreign cleanup rejection.
The patched positive control passed state-preservation
and verified-cleanup assertions.

The negative control does not independently demonstrate
every possible original-code state mutation.

## 5. Fork review and limitations

Controlled acquisition-time fork probes covered:

- VALIDATING
- RETAINING
- INITIALIZING

All three child processes exited with status 125.
Parent state, descriptors, acquisition completion,
SQLite usability and verified cleanup were preserved.

ISSUING, VERIFYING and PUBLISHING were not separately
exercised by these runtime fork probes.

Individual child descriptor cleanup was not certified.
Concurrent lifecycle fork, uncontrolled native fork
and duplicated descriptors remain unsupported.

AG-T17 acceptance is limited to the reviewed research
boundary. It does not close the separate G04 gate.

## 6. Evidence identifiers

Consolidated acceptance evidence:

pqc-g03-c7b1-formal-acceptance.txt
SHA256:
c1f9b0ce747823bdef0328ad272df675e8df05f92636f32a021040569829571b

Final regression:

pqc-g03-c6e3c-final-regression.txt
SHA256:
79923a5b54e9a9f6ff95c79f18b0afee204e7db580cafcb51bc27290d2ab8d59

Historical inventory:

pqc-g03-c7a-r2-exact-inventory.txt
SHA256:
3239a84fb3d390fa90621a672749cb1763ee7bd8f2c80bd91df2eb757c42c7b6

Acquisition fork probes:

pqc-g03-c6e3b2-fork-probe.txt
SHA256:
bec21fc2577da71ffa4a744d21153011b1420dceb574a6c6b5bc2b4f924674c1

These identifiers refer to external local audit reports.
This record does not imply that the reports are tracked
inside the repository.

## 7. Remaining security gates

G01: ACCEPTED within research scope
G02: ACCEPTED within research scope
G03: ACCEPTED within research scope
G04: PENDING - Fork isolation
G05: PENDING - Validator dispatch
G06: PENDING - SQLite path identity

These gate identifiers refer to the managed ownership
research roadmap, not the separately numbered handshake
transition guards.

B2: NOT ACCEPTED
CC-009: OPEN
Android production integration: NOT AUTHORIZED
Automatic orphan recovery: NOT AUTHORIZED

## 8. Final decision

G03 is accepted within the documented Linux research
scope based on implementation review, adversarial
verification, regression preservation and scoped
process-isolation evidence.

This acceptance is not a production security
certification and does not close deferred gates.
