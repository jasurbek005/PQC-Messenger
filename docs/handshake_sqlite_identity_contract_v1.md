# Handshake SQLite Identity Contract V1

Status: DRAFT
Gate: G06
Scope: Linux host research
Production Android approval: NOT GRANTED
Automatic orphan recovery: NOT AUTHORIZED
Related requirement: CC-009 (OPEN)

## 1. Security objective

Preserve database ownership and managed SQLite
connection lifecycle guarantees within the
documented cooperating-process security model.

Distinguish filesystem path identity validation
from exact SQLite internal descriptor binding.

## 2. Threat model

The database directory is private and controlled
by trusted cooperating application processes.

Arbitrary privileged filesystem modification,
malicious same-UID mutation, arbitrary Python
execution, and unsupported native fork paths
are outside this security contract.

Advisory ownership does not prevent direct
SQLite access by non-cooperating processes.

## 3. Security requirements

SI-001: Database paths must be absolute and
canonical within the supported path model.

SI-002: The database directory must have the
expected owner, permissions, and identity.

SI-003: The database file must be regular,
single-linked, and owned by the expected UID
with permissions 0600.

SI-004: The ownership descriptor identity
must match the current database path identity.

SI-005: Database ownership must be validated
before managed SQLite acquisition.

SI-006: Managed SQLite acquisition must not
implicitly create a missing database.
Explicit creation belongs to DatabaseOwnership.

SI-007: Managed SQLite initialization must
verify ownership after connection acquisition
and before publishing the OPEN state.

SI-008: Foreign key enforcement must be enabled
and verified before publishing OPEN.

SI-009: Synchronous FULL must be configured
and verified before publishing OPEN.

SI-010: Initialization verification failures
must prevent publication of OPEN.

SI-011: Known-handle initialization failures
must follow verified cleanup ordering.

SI-012: Uncertain acquisition or cleanup effects
must preserve existing fail-closed guarantees.

SI-013: Managed access must not silently
downgrade to unmanaged SQLite access.

SI-014: Existing acquisition, retention, token,
authority, process and thread boundaries must
remain intact.

SI-015: SQLite auxiliary files must remain
within the documented private-directory model.
Independent auxiliary descriptor identity
certification is not implied.

SI-016: Exact SQLite internal descriptor binding
must not be claimed without direct evidence.

SI-017: Existing DELETE and WAL behavior must
remain compatible with the research contract.

SI-018: Previously accepted G01-G04 invariants
must remain intact.

SI-019: Regression inventory and descriptor
cleanup evidence must be preserved.

SI-020: Android implementation must remain
unchanged during G06 research.

## 4. Candidate implementation hardening

G06-R01: Exact SQLite descriptor identity.

The standard Python sqlite3 connection does not
expose a public fileno interface.

PRAGMA database_list reports database filenames.
It does not certify internal descriptor identity.

Disposition: explicit research limitation.

G06-R02: Database creation policy.

Evaluate SQLite URI mode=rw for managed opening.
Explicit database creation remains the
responsibility of DatabaseOwnership.

G06-R03: Initialization configuration.

Evaluate readback verification of foreign_keys
and synchronous before OPEN publication.

G06-R04: Auxiliary SQLite files.

Review WAL, SHM and rollback journal behavior
within the private-directory security model.

G06-R05: Managed and legacy access separation.

Preserve the existing documented research API
boundary without silent fallback.

## 5. Required verification

- Canonical database path preservation.
- Existing database opening.
- Explicit database creation policy.
- Foreign key configuration verification.
- Synchronous FULL configuration verification.
- Initialization failure cleanup.
- Acquisition uncertainty preservation.
- Resource retention and token consistency.
- Independent ownership exclusion.
- DELETE and WAL compatibility.
- Parent descriptor snapshot preservation.
- Full regression inventory preservation.
- Android source preservation.

## 6. Baseline evidence

G06-A3 targeted regression: 69/69 passed.
Failures: 0.
Errors: 0.
Skipped: 0.
Expected failures: 0.
Unexpected successes: 0.

Runtime: Python 3.14.10 and SQLite 3.53.4.

SQLite URI support: observed.
Foreign keys readback: verified in runtime probe.
Synchronous FULL readback: verified in runtime probe.
Public SQLite connection fileno: unavailable.

These runtime probes do not establish that the
current ManagedConnection implementation
performs configuration readback.

## 7. Limitations

No exact SQLite internal descriptor binding
certification.

No claim that path checks eliminate TOCTOU races.

No physical power-loss durability certification.

No arbitrary same-UID filesystem mutation
protection guarantee.

No production Android approval.

No automatic orphan recovery authorization.

## 8. Acceptance status

G06 remains OPEN.

Implementation review, permanent regression
tests, full regression and formal disposition
are required before scoped acceptance.

G05 formal acceptance remains pending.

CC-009 remains OPEN.
