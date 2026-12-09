# Validator Dispatch Scoped Acceptance V1

Gate: G05
Stage: G05-FA4
Date: 2026-12-09
Scope: Linux host research model
Status: ACCEPTED WITHIN LINUX RESEARCH SCOPE

Historical review commit:
c40050c95a679f1127e075cf3a010d3907fc2f80

Reviewed current implementation:
c4ba69114c6fb635b16e94583d851f212598b442

## 1. Acceptance scope

The scoped acceptance covers cooperating callers,
trusted runtime components, accidental misuse
and reviewed resource lifecycle failures.

It does not establish isolation against arbitrary
malicious in-process Python execution.

This record is an internal research disposition,
not independent security certification.

## 2. Historical records

The original G05 contract and review are preserved
without modification.

Their historical DRAFT and PENDING labels describe
the original review stages.

This acceptance record supersedes the historical
G05 gate status without altering the original evidence.

## 3. Requirement disposition

SUPPORTED denotes positive evidence within the
reviewed scope, not exhaustive verification.

PRESERVATION PASS denotes the documented
regression or source preservation checks.

| Requirement | Disposition | Reviewed property |
|---|---|---|
| VD-001 | SUPPORTED | Exact managed authority |
| VD-002 | SUPPORTED | Resource identity binding |
| VD-003 | SUPPORTED | Lifecycle state validation |
| VD-004 | SUPPORTED | Exact token binding |
| VD-005 | SUPPORTED | Acquisition phase and permit |
| VD-006 | SUPPORTED | Cleanup serialization |
| VD-007 | SUPPORTED | Rejection atomicity |
| VD-008 | SUPPORTED | Fail-closed semantics |
| VD-009 | SUPPORTED | Managed access boundary |
| VD-010 | SUPPORTED | Process identity and lock ordering |
| VD-011 | SUPPORTED | Legitimate managed lifecycle |
| VD-012 | PRESERVATION PASS | Existing G01-G04 regression baseline |
| VD-013 | SUPPORTED | Descriptor and registry integrity |
| VD-014 | PRESERVATION PASS | Android source preservation |

Requirements reviewed: 14
Supported: 12
Preservation PASS: 2

No requirement is promoted to exhaustive verification.

## 4. Regression evidence

Historical G05 evidence:

- Defensive regression: 142/142 PASS.
- Recovery regression: 50/50 PASS.
- Extended regression: 172/172 PASS.
- Full regression: 1325/1325 PASS.
- Full regression duration: 49.041 seconds.
- Exact execution inventory: PASS.
- Exact success inventory: PASS.
- Parent FD snapshot: EXACT MATCH.
- Python source snapshot: 104/104 unchanged.

Subsequent G06 evidence:

- Original tests preserved: 1325/1325.
- Additional permanent tests: 12/12.
- Full regression: 1337/1337 PASS.
- Full regression duration: 50.445 seconds.
- Failures: 0.
- Errors: 0.
- Skipped: 0.
- Expected failures: 0.
- Unexpected successes: 0.
- Exact execution inventory: PASS.
- Exact success inventory: PASS.
- Parent FD snapshot: EXACT MATCH.
- Python source snapshot: 105/105 unchanged.

The regression groups overlap.

G05 introduced no new permanent tests.

FA1, FA2 and FA3 reuse historical regression
evidence and do not constitute new test executions.

## 5. G05-R01 disposition

Classification: Structural consistency observation.

The original five class-bound and four
instance-bound validator calls are preserved.

Mixed dispatch alone does not establish
a vulnerability or authority bypass.

Dispatch uniformity is not an independent
security acceptance criterion.

The rejected standardization experiment
produced four targeted regression failures.

The original implementation was restored.
Recovery regression: 50/50 PASS.

The descriptor increase from 3 to 10 during
the rejected experiment remains unexplained.

Rejected implementation: NOT ACCEPTED.

No rejected implementation change is included
in this scoped acceptance.

Trusted test instrumentation is not a supported
production extension interface.

## 6. Post-G05 implementation review

The G06 implementation modifies managed SQLite
opening and configuration readback.

Database ownership, process ownership,
operation lifecycle and fork isolation core
source files remain unchanged.

The original regression test inventory
and original test source are preserved.

The current ManagedConnection implementation
has passed the documented G06 regression.

This record does not formally accept G06.

## 7. Limitations

- No exhaustive deadlock freedom proof.
- No exhaustive concurrency verification.
- No arbitrary malicious Python isolation guarantee.
- No source mutation sensitivity certification.
- No individual fatal-child descriptor certification.
- No explanation of the rejected experiment FD increase.
- No independent security certification.
- No production readiness claim.

Parent descriptor preservation applies to the
observed regression process snapshots.

It does not establish descriptor closure for
every possible execution path.

## 8. Evidence references

Historical evidence:

- pqc-g05-c2b2-defensive-patch.txt
- pqc-g05-c2b2-r1-rollback.txt
- pqc-g05-c2b4-dispatch-policy.txt
- pqc-g05-c3a-extended-regression.txt
- pqc-g05-d1-full-regression.txt
- pqc-g05-d1-test-inventory.txt
- pqc-g05-d2-exact-contract.txt
- pqc-g05-d3-process-lock-review.txt
- pqc-g05-e1-final-review.txt
- pqc-g05-f1-final-disposition.txt

Subsequent evidence:

- pqc-g06-c2-full-regression.txt
- pqc-g06-c2-test-inventory.txt
- pqc-g06-d4b-final-disposition.txt
- pqc-g05-fa1-acceptance-review.txt
- pqc-g05-fa2-semantic-review.txt

## 9. Gate disposition

G01: ACCEPTED within Linux research scope.
G02: ACCEPTED within Linux research scope.
G03: ACCEPTED within Linux research scope.
G04: ACCEPTED within Linux research scope.
G05: ACCEPTED within Linux research scope.
G06: REVIEWED; FORMAL ACCEPTANCE PENDING.

B2: NOT ACCEPTED.
CC-009: OPEN.

Automatic orphan recovery: NOT AUTHORIZED.
Android production integration: NOT AUTHORIZED.

## 10. Approval state

Requirement review: COMPLETE.
Evidence integrity review: COMPLETE.
Scoped acceptance documentation: COMPLETE.
Final approval: RECORDED for Linux research scope.
Acceptance commit: This record is intended for the FA4 commit.
Final backup verification: PENDING.

G05 is accepted within the documented research scope.
Final evidence backup verification remains pending.
This acceptance does not authorize production use.
