# Handshake SQLite Identity Review V1

Gate: G06
Review stage: G06-D2-B
Date: 2026-12-09
Scope: Linux host research
Status: REVIEWED — SCOPED ACCEPTANCE PROPOSED

Production Android approval: NOT GRANTED
Automatic orphan recovery: NOT AUTHORIZED
G05 formal acceptance: PENDING
CC-009: OPEN

## 1. Implementation changes

ManagedConnection now opens existing databases
using a SQLite file URI with mode=rw and uri=True.

Explicit database creation remains the
responsibility of DatabaseOwnership.

Foreign key enforcement and synchronous FULL
are configured and read back before OPEN
publication.

Configuration mismatches reject initialization.

Existing ownership verification, acquisition
permits, retention, token retirement and cleanup
mechanisms remain in place.

## 2. Requirement traceability

SUPPORTED means positive evidence exists within
the documented research scope. It does not mean
exhaustive verification or independent security
certification.

VERIFIED means the specified behavior was
observed in the identified regression cases.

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

## 3. Regression evidence

Original regression inventory: 1325
New permanent tests: 12
Full regression inventory: 1337

Executed: 1337
Passed: 1337
Failures: 0
Errors: 0
Skipped: 0
Expected failures: 0
Unexpected successes: 0

Runtime: 50.445 seconds.

Execution inventory: EXACT MATCH
Success inventory: EXACT MATCH
Parent FD snapshot: EXACT MATCH
Python source snapshot: EXACT MATCH

Python source files before: 105
Python source files after: 105

## 4. Auxiliary SQLite files

SQLite runtime version: 3.53.4.

G06-D2-A observed DELETE rollback journal,
WAL and SHM files within a private directory.

Observed database and auxiliary files:

- Regular file type.
- Expected effective UID.
- Permissions 0600.
- Single hard link.
- Private directory placement.

Auxiliary files were absent after successful
connection closure in the tested cases.

Parent descriptor snapshot was unchanged.

This evidence comes from a direct SQLite probe.
It is not independent certification of managed
auxiliary descriptor identity.

## 5. Finding dispositions

G06-R01:
Exact SQLite internal descriptor identity remains
an explicit research limitation.

G06-R02:
Existing-only managed opening implemented and
verified in the documented regression cases.

G06-R03:
Configuration readback implemented and verified
in the documented regression cases.

G06-R04:
Auxiliary file behavior observed within the
private-directory runtime model.
Independent descriptor certification remains open.

G06-R05:
Existing managed and legacy API separation
preserved. No new unmanaged fallback introduced.

## 6. Verification limitations

SI-T03 verifies managed URI parameters and
missing-file SQLite behavior separately.

SI-T09 verifies an exception after cursor close.
It does not cover every possible cursor closure
failure or simultaneous failure combination.

SI-T10 and SI-T11 verify journal mode selection,
data access and successful reopening in the
tested cases. They do not certify every
journal recovery or crash durability behavior.

No mutation sensitivity certification.

No exact SQLite internal descriptor binding
certification.

No independent auxiliary descriptor identity
certification.

No claim that filesystem path checks eliminate
TOCTOU races.

No arbitrary same-UID or privileged filesystem
mutation protection guarantee.

No physical power-loss durability certification.

No exhaustive concurrency or failure-path proof.

Parent descriptor snapshots do not certify
individual fatal-child descriptor cleanup.

No independent production security certification.

## 7. Scope and dependency disposition

The evidence supports the proposed G06
research disposition within the documented
cooperating-process private-directory model.

SI-015 retains limited evidence status.

G06 must not be interpreted as certifying
exact SQLite descriptor identity.

G05 formal acceptance remains pending.

CC-009 remains OPEN.

Production Android integration and automatic
orphan recovery remain unauthorized.

The contract remains DRAFT pending final
disposition.

## 8. Evidence records

- pqc-g06-a3-path-identity.txt
- pqc-g06-b1-security-contract.txt
- pqc-g06-b2b-opening-hardening.txt
- pqc-g06-b2c-pragma-verification.txt
- pqc-g06-c1b-permanent-regression.txt
- pqc-g06-c2-full-regression.txt
- pqc-g06-c2-test-inventory.txt
- pqc-g06-c2-added-tests.txt
- pqc-g06-d1-traceability.txt
- pqc-g06-d1-r1-traceability.txt
- pqc-g06-d2a-auxiliary-verification.txt

## 9. Final status

Implementation review: COMPLETE
Permanent regression: 12/12 PASS
Full regression: 1337/1337 PASS
Requirement review: COMPLETE
Scoped acceptance: PROPOSED
Formal disposition: PENDING
G06: OPEN
