# Handshake Connection Ownership Acceptance V1

Gate: B2 — Connection Ownership
Review stage: B2-D4-R1
Date: 2026-12-09
Scope: Linux host research model only
Status: ACCEPTED WITHIN LINUX RESEARCH SCOPE

Reviewed baseline:
7a6f640a9f8372f02715d2649c88dfb2fc481b5d

Formal approval: RECORDED (ACCEPT-B2)
Acceptance commit: Recorded by the containing Git commit
Final backup verification: PENDING

## 1. Acceptance scope

This record accepts the existing
connection ownership primitive and current
ManagedConnection lifecycle interface.

This scoped acceptance does not establish acceptance of the
complete managed handshake runtime.

The historical managed runtime contract remains
unchanged and retains its DRAFT status.

No requirement status is promoted by this record.

## 2. Requirement disposition

| Requirement | Description | Disposition |
|---|---|---|
| MRT-001 | Exclusive ownership | SUPPORTED |
| MRT-002 | Bootstrap ordering | PARTIAL SUPPORT |
| MRT-003 | Runtime authority | PARTIAL SUPPORT |
| MRT-004 | Connection lifetime | SUPPORTED |
| MRT-005 | Initialization failure | SUPPORTED |
| MRT-006 | Transaction lifetime | DEFERRED |
| MRT-007 | Worker lifetime | DEFERRED |
| MRT-008 | Admission atomicity | PARTIAL SUPPORT |
| MRT-009 | Recovery isolation | DEFERRED |
| MRT-010 | Fail closed | SCOPED SUPPORT |
| MRT-011 | Shutdown | PARTIAL SUPPORT |
| MRT-012 | Fork isolation | SCOPED SUPPORT |
| MRT-013 | Replay preservation | DEFERRED |
| MRT-014 | Compatibility boundary | SCOPED SUPPORT |
| MRT-015 | Raw resource exposure | SCOPED SUPPORT |
| MRT-016 | Production isolation | PRESERVATION PASS |

Disposition totals:

- SUPPORTED: 3
- SCOPED SUPPORT: 4
- PRESERVATION PASS: 1
- PARTIAL SUPPORT: 4
- DEFERRED: 4

Requirement inventory: 16/16.

These dispositions are not sixteen completed
implementation requirements.

## 3. Semantic review

MRT-001:
SUPPORTED within the existing Linux database
ownership and cooperating-process model.
Exact SQLite internal descriptor binding
is not certified.

MRT-002:
PARTIAL SUPPORT.
Ownership precedes managed connection creation.
Managed schema initialization remains pending.

MRT-003:
PARTIAL SUPPORT.
Connection authority binding is supported.
Unified runtime authority remains pending.

MRT-004:
SUPPORTED.
Connection token lifetime and verified cleanup
are supported by existing engineering evidence.

MRT-005:
SUPPORTED within reviewed failure scenarios.
Uncertain cleanup blocks ownership release.
Exhaustive failure coverage is not established.

MRT-006:
DEFERRED.
Managed transaction and executescript lifetime
require B3 implementation and verification.

MRT-007:
DEFERRED.
Managed coordinator and worker integration
require B4 review.

MRT-008:
PARTIAL SUPPORT.
Connection admission is supported.
Runtime-wide shutdown and recovery admission
serialization remains pending.

MRT-009:
DEFERRED.
Exclusive ownership alone does not establish
runtime-wide recovery quiescence.

MRT-010:
SCOPED SUPPORT.
Reviewed managed connection failure behavior
does not certify future runtime interfaces.

MRT-011:
PARTIAL SUPPORT.
Connection cleanup is supported.
Complete runtime draining remains pending.

MRT-012:
SCOPED SUPPORT.
Previously accepted G04 fork isolation applies
only within its documented research scope.

MRT-013:
DEFERRED.
Managed recovery replay preservation
requires B6 verification.

MRT-014:
SCOPED SUPPORT.
Managed connection and legacy research APIs
remain distinct.
Concurrent unmanaged database access is outside
the cooperating-process contract.

MRT-015:
SCOPED SUPPORT.
The current public connection lifecycle API
has no direct raw connection return.
Future SQL and cursor APIs are not certified.
This is not an arbitrary Python sandbox.

MRT-016:
PRESERVATION PASS.
Production Android source remains unchanged.
CC-009 remains OPEN.

## 4. Remaining obligations

- MRT-002: Managed schema integration.
- MRT-003: Unified runtime authority.
- MRT-006: B3 transaction lifecycle.
- MRT-007: B4 worker lifecycle.
- MRT-008: Runtime-wide admission serialization.
- MRT-009: B6 recovery isolation.
- MRT-011: B5 runtime shutdown and drain.
- MRT-013: B6 replay preservation.

All eight obligations remain open.

The partial and deferred requirements must be
revisited at the relevant implementation gates.

MRT-015 must be reviewed again when managed SQL,
cursor or transaction interfaces are introduced.

## 5. Regression evidence

B2-C executed the full regression suite again.

- Expected tests: 1337.
- Executed tests: 1337.
- Successful tests: 1337.
- Failures: 0.
- Errors: 0.
- Skipped: 0.
- Expected failures: 0.
- Unexpected successes: 0.
- Discovery inventory: EXACT MATCH.
- Execution inventory: EXACT MATCH.
- Success inventory: EXACT MATCH.
- Parent FD snapshot: EXACT MATCH.
- Python source snapshot: EXACT MATCH.
- Core and legacy source integrity: 6/6 PASS.
- Contract integrity: 5/5 PASS.

Historical inventory: 1325 + 12 = 1337.

No new permanent tests were introduced during
the B2 review.

B2-D3 does not execute another regression.

## 6. Correction disposition

No new security defect was established by the
reviewed evidence.

Correction decision: NO PATCH.

This decision does not certify the absence of
security defects.

No implementation or test changes are included
in this scoped acceptance record.

## 7. Limitations

Scope: Linux host research only.

Accepted scope:
B2 connection ownership and the current
ManagedConnection lifecycle interface.

Not included:
- Managed schema initialization.
- Unified runtime authority.
- Managed transaction ownership.
- Managed coordinator and worker ownership.
- Runtime-wide shutdown and draining.
- Managed recovery authorization.
- Managed recovery replay preservation.
- Exact SQLite internal descriptor binding.
- Independent auxiliary descriptor certification.
- TOCTOU elimination.
- Exhaustive concurrency and failure coverage.
- Source mutation sensitivity certification.
- Physical power-loss certification.
- Arbitrary malicious Python isolation.
- Independent production security certification.

SI-015: LIMITED EVIDENCE
SI-016: DOCUMENTED LIMITATION

The 1337 successful regression tests do not
establish implementation of all MRT requirements.

No new security defect was established by the
reviewed evidence. This is not certification
that security defects are absent.

## 8. Evidence manifest

- `pqc-b2-b2a-semantic-audit.txt`
  SHA-256: `51f16eaa1e473e4dd245c7b8d429860fdc662d4090f5928f7392dc1f38a90cd5`
- `pqc-b2-b2b-semantic-disposition.txt`
  SHA-256: `ba0a1d4c146e07936a8b850fc09427eef9eed680eb206aae3b3114fbb637c916`
- `pqc-b2-b3-correction-review.txt`
  SHA-256: `39ebca7f54ed55ff086e07ca19db1f6f58103e08d3d381a24c2358a8c24da42f`
- `pqc-b2-c-full-regression.txt`
  SHA-256: `78b081e9c4c0e79e319d0872630e6ab6781b038f0a6dec735a46ea787821b904`
- `pqc-b2-c-test-inventory.txt`
  SHA-256: `7fe12e0f33d20a547ab06b4b1013fb2bce2aa4006ff15a8f6734eb32365a181b`
- `pqc-b2-d1-acceptance-preflight.txt`
  SHA-256: `47d5abe67e5686e94b093029c7e854634c7abcae15435937d675f3c69366b502`
- `pqc-b2-d2-semantic-review.txt`
  SHA-256: `9a3d8eaeac1f44ae6a2e7da8e983f8672524c07e2105030a88e1de6878e19eba`

The evidence files are retained externally to
the repository pending final backup verification.

## 9. Gate disposition

G01-G06: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

B2: ACCEPTED WITHIN LINUX RESEARCH SCOPE.
B2 formal acceptance: RECORDED.
B3-B7: NOT ACCEPTED.

CC-009: OPEN.

Production Android integration: NOT AUTHORIZED.
Automatic orphan recovery: NOT AUTHORIZED.

Final approval: RECORDED (ACCEPT-B2).
Acceptance commit: Recorded by the containing Git commit.
Final backup verification: PENDING.

This document does not authorize any subsequent
implementation gate or production deployment.
