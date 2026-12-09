# Handshake SQLite Identity Acceptance V1

Gate: G06
Stage: G06-FA4
Status: ACCEPTED WITHIN LINUX RESEARCH SCOPE
Scope: Linux host research

Final approval: GRANTED WITHIN LINUX RESEARCH SCOPE
Acceptance commit: RECORDED BY GIT HISTORY
Final backup verification: PENDING

Production Android approval: NOT GRANTED
Automatic orphan recovery: NOT AUTHORIZED
CC-009: OPEN

## 1. Acceptance purpose

This record establishes formal acceptance of G06
within the documented Linux host research scope.

The scoped acceptance applies to cooperating
callers operating within a controlled private
directory and the existing managed ownership model.

It does not extend the threat model to arbitrary
malicious in-process code, privileged filesystem
mutation or noncooperating same-UID processes.

This record does not constitute independent
security certification or production approval.

## 2. Historical document preservation

The following documents remain unchanged:

- handshake_sqlite_identity_contract_v1.md
- handshake_sqlite_identity_review_v1.md

Their historical status and dependency statements
describe the engineering stage at which they
were created.

The historical contract remains DRAFT.

This acceptance record provides the subsequent
gate disposition following explicit approval.

Historical evidence must not be rewritten to
suggest that formal acceptance existed earlier.

## 3. G05 prerequisite

G05 formal acceptance has been completed within
the documented Linux research scope.

Acceptance commit:

0d6fc1aa3049d9c9311fd3ebcf003483961ffa44

G05-FA5 backup and restore verification passed.

The G05 acceptance commit introduced no changes
to G06 implementation or test source.

## 4. G06 implementation disposition

Existing-only SQLite opening is implemented
using a file URI with mode=rw and uri=True.

Explicit database creation remains the
responsibility of DatabaseOwnership.

Foreign key enforcement is configured and
read back before OPEN publication.

Synchronous FULL is configured and read back
before OPEN publication.

Configuration mismatches reject initialization.

Existing ownership verification, acquisition,
retention, operation token binding and cleanup
mechanisms remain preserved.

No new unmanaged fallback was introduced.

## 5. Requirement dispositions

SUPPORTED denotes positive evidence within
the documented research scope.

VERIFIED denotes behavior observed in the
identified regression cases.

PRESERVATION PASS denotes preservation of
the identified baseline or source scope.

LIMITED EVIDENCE and DOCUMENTED retain their
historical meanings and are not upgraded
to VERIFIED by this scoped acceptance.

| Requirement | Disposition | Evidence |
|---|---|---|
| SI-001 | SUPPORTED | Existing ownership validation; SI-T01 and SI-T02 |
| SI-002 | SUPPORTED | Existing directory validation and ownership regression |
| SI-003 | SUPPORTED | Existing database file validation and ownership regression |
| SI-004 | SUPPORTED | Ownership descriptor/path validation; not SQLite descriptor certification |
| SI-005 | SUPPORTED | Existing acquisition validation and acquisition regression |
| SI-006 | VERIFIED | Existing-only URI configuration; SI-T01 and SI-T03 |
| SI-007 | SUPPORTED | Initial and final ownership verification preserved |
| SI-008 | VERIFIED | SI-T04 and SI-T06 |
| SI-009 | VERIFIED | SI-T05 and SI-T07 |
| SI-010 | VERIFIED | SI-T06 through SI-T09, tested failure cases |
| SI-011 | SUPPORTED | Existing cleanup ordering; SI-T06 through SI-T09 |
| SI-012 | SUPPORTED | Existing acquisition uncertainty and cleanup regression |
| SI-013 | SUPPORTED | Managed opening implementation and existing API boundary |
| SI-014 | SUPPORTED | Existing authority, token, retention and acquisition regression |
| SI-015 | LIMITED EVIDENCE | SI-T10, SI-T11 and G06-D2-A direct SQLite runtime probe |
| SI-016 | DOCUMENTED | Exact SQLite internal descriptor binding not certified |
| SI-017 | VERIFIED | SI-T10 and SI-T11 |
| SI-018 | PRESERVATION PASS | Original 1325 regression tests preserved and passed |
| SI-019 | VERIFIED | Exact execution, success, source and parent FD snapshots |
| SI-020 | PRESERVATION PASS | Android source unchanged |

Requirement inventory: 20/20

SUPPORTED: 10
VERIFIED: 6
PRESERVATION PASS: 2
LIMITED EVIDENCE: 1
DOCUMENTED LIMITATION: 1

## 6. Regression evidence

Original regression inventory: 1325
New permanent regression tests: 12
Full regression inventory: 1337

Executed: 1337
Passed: 1337
Failures: 0
Errors: 0
Skipped: 0
Expected failures: 0
Unexpected successes: 0

Historical runtime: 50.445 seconds.

Execution inventory: EXACT MATCH
Success inventory: EXACT MATCH
Parent FD snapshot: EXACT MATCH
Python source snapshot: EXACT MATCH

Python source files before: 105
Python source files after: 105

Original test inventory: PRESERVED
Android source: PRESERVED

No new regression execution was performed
during the formal acceptance review.

## 7. Auxiliary SQLite file evidence

SI-015 remains LIMITED EVIDENCE.

G06-D2-A observed SQLite 3.53.4 behavior
using a direct SQLite runtime probe.

Observed DELETE journal, WAL and SHM files
were regular files within a private directory.

Observed metadata included expected effective
UID, permissions 0600 and single hard links.

Auxiliary files were absent after successful
connection closure in the tested cases.

The parent descriptor snapshot was unchanged.

This direct SQLite probe does not independently
certify managed auxiliary descriptor identity.

## 8. Exact SQLite descriptor limitation

SI-016 remains a DOCUMENTED LIMITATION.

Python sqlite3 does not expose a public
database descriptor binding interface.

Ownership descriptor and pathname verification
do not establish the exact identity of SQLite's
internal database descriptor.

PRAGMA database_list filename observations
are not exact descriptor identity evidence.

No claim is made that existing-only opening
eliminates all filesystem TOCTOU races.

## 9. Verification limitations

SI-T03 verifies managed URI parameters and
missing-file SQLite behavior separately.

SI-T09 verifies an exception after cursor close,
not every possible cursor closure failure.

SI-T10 and SI-T11 verify journal selection,
data access and reopening in tested cases.

They do not certify every crash recovery or
journal durability behavior.

No exact SQLite internal descriptor certification.

No independent managed auxiliary descriptor
identity certification.

No source mutation sensitivity certification.

No arbitrary same-UID or privileged filesystem
mutation protection guarantee.

No exhaustive concurrency or failure-path proof.

No physical power-loss durability certification.

No individual fatal-child descriptor certification.

No independent security certification.

No production readiness claim.

## 10. Evidence records

- pqc-g06-a3-path-identity.txt
- pqc-g06-b1-security-contract.txt
- pqc-g06-b2b-opening-hardening.txt
- pqc-g06-b2c-pragma-verification.txt
- pqc-g06-c1b-permanent-regression.txt
- pqc-g06-c2-full-regression.txt
- pqc-g06-c2-test-inventory.txt
- pqc-g06-c2-added-tests.txt
- pqc-g06-d1-r1-traceability.txt
- pqc-g06-d2a-auxiliary-verification.txt
- pqc-g06-d2b-formal-review.txt
- pqc-g06-d3-review-commit.txt
- pqc-g06-d4a-evidence-backup.txt
- pqc-g06-d4b-final-disposition.txt
- pqc-g05-fa5-final-verification.txt
- pqc-g06-fa1-acceptance-review.txt
- pqc-g06-fa2-semantic-review.txt

## 11. Gate disposition

G01: ACCEPTED.
G02: ACCEPTED.
G03: ACCEPTED.
G04: ACCEPTED.
G05: ACCEPTED within Linux research scope.
G06: ACCEPTED WITHIN LINUX RESEARCH SCOPE.

SI-015: LIMITED EVIDENCE.
SI-016: DOCUMENTED LIMITATION.

B2: NOT ACCEPTED.
CC-009: OPEN.

Automatic orphan recovery: NOT AUTHORIZED.
Android production integration: NOT AUTHORIZED.

Final approval: GRANTED WITHIN LINUX RESEARCH SCOPE.
Acceptance commit: RECORDED BY GIT HISTORY.
Final backup verification: PENDING.

Explicit scoped approval has been recorded.
Final evidence backup and restore verification
remain pending under G06-FA5.
