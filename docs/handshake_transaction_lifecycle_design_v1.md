# Managed Transaction Lifecycle Design v1

Status: PROPOSED
Gate: B3
Stage: B3-B3-B
Scope: Linux host research only

## 1. Authority boundary

DatabaseOwnership remains the exclusive database
ownership authority.

ManagedConnection remains the sole owner of its
underlying SQLite connection.

A managed transaction must be bound to the exact:

- DatabaseOwnership instance;
- ManagedConnection instance;
- runtime authority;
- connection operation token;
- transaction operation token;
- process identity;
- thread identity.

No transaction may independently release database
ownership or expose the underlying SQLite connection.

## 2. Transaction states

NEW
BEGINNING
ACTIVE
COMMITTING
ROLLING_BACK
COMMITTED
ROLLED_BACK
REJECTED
FAILED_UNCERTAIN

COMMITTED and ROLLED_BACK represent verified
completion, including required cleanup and retirement.

REJECTED represents admission failure before effects,
with no outstanding transaction resources.

FAILED_UNCERTAIN is sticky and does not authorize
automatic retry, reset, or ownership release.

## 3. Allowed lifecycle transitions

NEW -> BEGINNING
NEW -> REJECTED
BEGINNING -> ACTIVE
BEGINNING -> ROLLING_BACK
BEGINNING -> REJECTED
BEGINNING -> FAILED_UNCERTAIN
ACTIVE -> COMMITTING
ACTIVE -> ROLLING_BACK
ACTIVE -> FAILED_UNCERTAIN
COMMITTING -> COMMITTED
COMMITTING -> FAILED_UNCERTAIN
ROLLING_BACK -> ROLLED_BACK
ROLLING_BACK -> FAILED_UNCERTAIN

All other transitions are prohibited.

BEGINNING -> REJECTED requires verified absence of
SQLite transaction effects and outstanding resources.

Terminal states cannot transition to ACTIVE.

## 4. Admission and tracking

Validate process and thread identity before acquiring
the connection mutex.

Validate connection state, exact ownership authority,
connection token and database identity.

Permit at most one managed transaction per connection.

Retain and bind the transaction resource before
creating its transaction operation token.

Register the exact transaction token before executing
BEGIN or changing transaction-specific SQLite settings.

A transaction token must not be usable or retireable
through generic operation APIs.

Publish ACTIVE only after successful BEGIN,
cursor cleanup and verification of in_transaction.

Admission uncertainty must retain ownership and block
further managed admission.

## 5. Read and write transactions

Write transactions use BEGIN IMMEDIATE.

Read transactions use BEGIN with a controlled read
operation interface.

Read-only enforcement must include:

- fixed permitted operation definitions;
- query_only configuration and readback;
- write rejection verification;
- verified restoration of configuration.

query_only alone is not a complete security boundary.

Nested transactions and savepoints are excluded
from the initial implementation.

## 6. Operation containment

Every SQLite operation requires the exact active
transaction and connection binding.

Only controlled internal statement definitions
may reach SQLite.

No arbitrary SQL, executescript, raw connection,
raw cursor, lazy cursor iterator or transaction
control statement is exposed to callers.

Return materialized data only.

Close every acquired cursor before publishing
operation results.

An operation result obtained before COMMIT must not
be represented as a verified durable write.

## 7. Commit protocol

Transition ACTIVE -> COMMITTING before COMMIT.

Revalidate the exact transaction and ownership binding.

Execute COMMIT and close its cursor.

Verify that in_transaction is false.

Verify restoration of transaction-specific settings.

Complete required transaction cleanup and retire
the exact transaction token.

Remove the transaction binding only after verified
completion and retirement.

Publish COMMITTED only after all required steps succeed.

An exception after COMMIT may represent a committed
database with uncertain acknowledgement or cleanup.

Do not infer rollback from a COMMIT exception.

Do not retry COMMIT automatically.

in_transaction=false alone does not prove whether
a failed COMMIT had durable effects.

## 8. Rollback protocol

Transition to ROLLING_BACK before issuing ROLLBACK.

Rollback authorization must remain distinct from
new operation admission.

Verified cleanup must be possible without reopening
invalidated operation admission.

Execute ROLLBACK when a transaction is known active.

Close its cursor and verify in_transaction=false.

Restore and verify transaction-specific settings.

Retire the exact transaction token and remove its
binding only after verified cleanup.

Publish ROLLED_BACK only after verified completion.

Unknown transaction outcome or cleanup effects
require FAILED_UNCERTAIN.

## 9. Failure retention

Uncertain BEGIN, COMMIT, ROLLBACK, cursor cleanup,
configuration restoration or token retirement must
not be represented as successful completion.

Preserve the exact transaction identity and all
available resource evidence.

Preserve the underlying connection retention.

Latch the connection and database owner into their
existing fail-closed cleanup-failure boundaries.

Block new managed operations and ownership release.

Do not blindly retry operations with uncertain effects.

Failure-latch propagation itself requires permanent
negative-path regression coverage.

## 10. Connection closure policy

Reject ordinary connection closure while a managed
transaction remains active or transitional.

Do not implicitly commit or roll back a transaction
from ordinary connection close.

An uncertain transaction prevents normal connection
cleanup and database ownership release.

After verified transaction completion, preserve
the existing B2 connection cleanup ordering:

SQLite close -> connection token retirement
-> connection retention release.

## 11. Serialization and reentrancy

Preserve process and thread validation.

Preserve the existing lock order:

connection -> database -> process -> lifecycle.

Do not introduce a reverse acquisition path.

Use explicit phase and operation guards because
RLock alone does not reject same-thread reentrancy.

Do not hold lifecycle locks across caller-controlled
transaction bodies or wait for workers under them.

Owner-side validation must not acquire a connection
mutex in reverse order.

No transaction operation is authorized in an
inherited child process.

Existing nonquiescent fork restrictions remain.

## 12. Schema initialization

Schema initialization must occur under verified
database ownership and a managed write transaction.

Use a fixed ordered sequence of internal schema
statements instead of unrestricted executescript.

Preserve schema constraints and replay semantics.

Schema integration details require API design review.

## 13. Legacy separation

DurableStore remains an unmanaged research fixture.

No automatic managed-to-unmanaged fallback.

No coordinator integration in this design stage.

No automatic orphan recovery.

## 14. Design obligation disposition

DR-001: PROPOSED - explicit transaction lifecycle.
DR-002: PROPOSED - commit outcome separation.
DR-003: PROPOSED - materialized result containment.
DR-004: PROPOSED - controlled transactional schema.
DR-005: PROPOSED - layered read-only enforcement.
DR-006: PROPOSED - sticky failure retention.
DR-007: PROPOSED - active transaction close rejection.
DR-008: PROPOSED - unmanaged fixture separation.
DR-009: PROPOSED - context and serialization guards.
DR-010: PROPOSED - permanent regression obligations.

## 15. Required verification

Permanent tests must cover successful read and write
transactions, verified rollback, schema atomicity,
resource identity, token binding, stale transactions,
reentrancy, thread isolation and connection closure.

Failure tests must distinguish errors before effects
from errors after effects.

Uncertain completion and retirement must preserve
ownership and prevent new admission.

Existing regression inventory must be preserved.

No implementation or runtime verification is claimed
by this design document.

## 16. Remaining decisions

Exact transaction API signatures.

Owner-side transaction binding and retirement API.

Statement catalog and parameter validation.

Failure-latch propagation and cleanup authorization.

Schema integration and journal mode policy.

Permanent test inventory and acceptance criteria.

## 17. Scope and disposition

G01-G06 remain accepted within Linux research scope.

B2 remains accepted within Linux research scope.

B3 remains OPEN.

B4-B7 remain not accepted.

CC-009 remains OPEN.

SI-015 remains limited evidence.

SI-016 remains a documented limitation.

This design does not establish physical power-loss
durability, exact SQLite descriptor binding,
arbitrary Python isolation or production readiness.

Production and automatic orphan recovery remain
unauthorized.
