# ADR-HS-002: Unified Atomic Session Persistence

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Date: 2026-11-28
- Decision ID: ADR-HS-002
- Related decision: ADR-HS-001
- Protocol version: 1
- Status: Accepted for research prototype
- Selected strategy: Unified Room Transaction
- User approval: Explicitly granted
- Implementation status: Not implemented
- Production approval: Not granted

## 2. Context

The authenticated hybrid post-quantum
handshake requires consistent installation
of application traffic keys and persistent
security state.

The current directional session storage
uses Android Keystore and AtomicFile.

Outgoing counters and incoming replay
state are stored separately in Room.

Independent file and database transactions
do not provide a shared atomic commit.

A crash between storage operations may
leave inconsistent security state.

The authenticated handshake must not
activate an incomplete session.

## 3. Existing architecture evidence

DirectionalSessionKeyStorage:

- Uses Android Keystore AES-256-GCM.
- Stores encrypted directional keys.
- Uses AtomicFile for individual records.
- Uses noBackupFilesDir.
- Rejects existing session key files.

DirectionalSecureSessionManager:

- Derives keys using the legacy schedule.
- Saves keys independently of Room.
- Does not enforce handshake authentication.

DirectionalSecureChatEngine:

- Loads directional keys by session ID.
- Allocates outgoing counters separately.
- Does not require an authenticated
  session activation record.

OutgoingCounterDao:

- Uses a Room transaction.
- Initializes missing counters to zero.
- Advances counters using conditional update.

ReplayStateDao:

- Uses a Room transaction.
- Inserts missing incoming replay state.
- Accepts strictly increasing counters.

AppDatabase:

- Current schema version is 4.
- No authenticated session entity.
- No handshake replay registry.

Backup configuration:

- Application backup is enabled.
- Backup rules are not finalized.

These findings are based on source review.

No crash exploit or real-device failure
has been demonstrated by this audit.

## 4. Decision

Select Unified Room Transaction.

Persist encrypted session key material,
authenticated session metadata, handshake
replay consumption, initial outgoing and
incoming counter state, and required
responder completion records within one
database transaction.

Android Keystore remains responsible
for protecting the wrapping key.

The database must never contain plaintext
application traffic keys.

## 5. Rejected alternative

Journal-based coordination between
AtomicFile and Room was considered.

This alternative could preserve more
of the existing storage implementation.

However, it introduces additional
cross-storage coordination requirements:

- Durable prepare records.
- Commit markers.
- Orphan file recovery.
- Partial installation reconciliation.
- Cross-storage concurrency control.
- More complex failure handling.

The unified database approach is selected
to reduce these coordination requirements.

## 6. Transaction boundary

The authenticated session installation
transaction must include:

1. Session identity and role binding.
2. Encrypted directional traffic keys.
3. Authenticated peer identity binding.
4. Protocol version and cipher suite.
5. Final transcript binding.
6. Handshake replay consumption.
7. Initial outgoing counter state.
8. Initial incoming replay state.
9. Required durable responder M4 record.
10. Session activation state.

All required records must become visible
as a consistent committed database state.

A failed transaction must not publish
a partially installed session.

## 7. Keystore boundary

Android Keystore operations are outside
the Room transaction boundary.

The wrapping key must be available
before session installation begins.

A new wrapping key must not silently
replace a missing key required by
existing encrypted session records.

Wrapping failure must prevent installation.

A database transaction failure must not
trigger deletion of a shared wrapping key.

Keystore initialization, invalidation,
rotation and recovery require separate
lifecycle specifications.

## 8. Key wrapping requirements

Use Android Keystore-backed AES-256-GCM.

Use a fresh provider-generated IV for
each wrapping operation.

Use authenticated associated data to
bind encrypted keys to immutable session
metadata.

The binding must include an unambiguous
storage domain, format version, session
identity, local role, protocol suite and
authenticated peer context.

The exact binary storage format and AAD
encoding will be specified separately.

Reject corrupted or incompatible records.

Never fall back to plaintext storage.

## 9. Authenticated installation

Only the authenticated handshake
coordinator may authorize installation.

The installation contract must require
verified context-bound handshake evidence.

An arbitrary Boolean flag must not
authorize production session installation.

Do not expose an unrestricted public API
that accepts arbitrary application keys
and marks them authenticated.

The new handshake traffic keys must not
be re-derived using the legacy session
key schedule.

## 10. Counter initialization

Initialize outgoing nextCounter to zero
only during first successful installation.

Represent an unused incoming replay
state explicitly.

The initial incoming state must permit
the first valid packet with counter zero.

The exact incoming sentinel or nullable
representation requires schema design.

Never initialize a missing counter
during authenticated session loading.

Missing or inconsistent counter state
must block authenticated traffic.

Duplicate installation must not reset
either counter state.

## 11. Replay consistency

Consume the authenticated handshake
replay reservation in the same transaction
as session installation.

A consumed handshake identity must not
authorize another installation.

Completed response cache expiry must
not reopen a consumed handshake.

Session deletion must not automatically
remove the required replay tombstone.

Safe tombstone retirement remains
an unresolved production requirement.

## 12. Responder completion

The responder must prepare the exact
M4 response before installation.

Required completion cache capacity must
be reserved before successful installation.

Persist the required M4 response record
within the installation transaction.

Do not release M4 before durable
completion has been confirmed.

Duplicate authenticated M3 processing
must not reinstall the session.

Retransmit only the exact cached M4
when permitted by current policy.

## 13. Initiator completion

The initiator must verify M4 before
authorizing session installation.

Install the authenticated session using
the final transcript-derived traffic keys.

Application traffic remains blocked
until durable installation is confirmed.

A duplicate M4 must not reinstall
the session or reset counters.

## 14. Commit outcomes

DURABLE:

The complete expected transaction
has been confirmed committed.

The session may become available after
all applicable activation gates pass.

FAILED:

The transaction is confirmed not committed.

No application session is activated.

Release owned temporary secrets and
apply the required replay failure policy.

UNKNOWN:

The durable outcome is uncertain.

Block application traffic.

Do not blindly retry installation.

Do not blindly abort or delete records.

Enter reconciliation and inspect durable
state using the expected session identity
and immutable handshake binding.

## 15. Crash recovery

Recovery must distinguish:

- No committed installation.
- Complete matching installation.
- Conflicting installation.
- Inconsistent or corrupted records.
- Unavailable wrapping key.
- Unavailable database.

Only a complete matching installation
that passes current security policy
may become usable.

A missing or corrupted record must not
be silently recreated as an active session.

A failed read must not be interpreted
as proof that a transaction did not commit.

Recovery must not require regenerating
the original handshake secrets.

## 16. Activation gate

Authenticated application traffic requires:

- A committed authenticated session.
- Valid encrypted directional key records.
- Successful authenticated key unwrapping.
- Matching immutable session metadata.
- Valid outgoing counter state.
- Valid incoming replay state.
- Consumed handshake replay identity.
- Current applicable trust policy.
- No unresolved recovery condition.

Session existence alone is insufficient.

## 17. Legacy compatibility

Preserve existing storage and regression
tests during prototype development.

Legacy sessions must remain distinguishable
from authenticated handshake sessions.

Legacy records must not be promoted to
authenticated sessions without a new
authenticated handshake.

The authenticated traffic path must
never fall back to legacy key storage.

Legacy APIs must not bypass the new
authenticated installation contract.

## 18. Backup and rollback

A unified Room transaction does not
provide protection against restoration
of an older complete database snapshot.

Backup and device transfer rules must
be explicitly reviewed.

Security-critical session records must
not be restored without a defined
security-state recovery policy.

Keystore availability does not prove
that stored counters are current.

Storage rollback protection remains
an unresolved production blocker.

## 19. Concurrency

Session installation must be create-only.

Database uniqueness constraints must
protect immutable session identity
and handshake replay identity.

Concurrent duplicate installation
must not overwrite committed records.

Trust changes, session closure, key
loading and counter allocation require
coordinated lifecycle rules.

No active worker may use a session
after its authorization has been
invalidated under the defined policy.

The exact ownership and synchronization
model will be specified separately.

## 20. Security invariants

AT-I01: No plaintext traffic keys in Room.

AT-I02: No unauthenticated installation.

AT-I03: No partial session activation.

AT-I04: No duplicate installation.

AT-I05: No counter reinitialization.

AT-I06: No replay reopening.

AT-I07: No M4 release before durable commit.

AT-I08: No blind retry after uncertain commit.

AT-I09: No legacy authentication bypass.

AT-I10: No traffic with missing session state.

AT-I11: No silent wrapping key replacement.

AT-I12: No silent recovery from corruption.

## 21. Implementation consequences

Required future work:

- Authenticated session storage schema.
- Database migration strategy.
- Versioned encrypted key record format.
- Canonical storage AAD specification.
- Keystore wrapping key lifecycle.
- Authenticated installation contract.
- Atomic replay and counter initialization.
- Durable completion response storage.
- Commit outcome reconciliation.
- Authenticated traffic activation gate.
- Session closure coordination.
- Backup and rollback policy.
- Crash and concurrency testing.

No database schema version is selected
by this decision.

## 22. Validation requirements

Future validation must include:

- Transaction rollback after each write.
- Duplicate installation rejection.
- Counter preservation.
- Replay preservation.
- M4 release gating.
- Missing record rejection.
- Corrupted ciphertext rejection.
- Missing wrapping key rejection.
- Uncertain commit reconciliation.
- Concurrent installation attempts.
- Process termination during commit.
- Device reboot and storage recovery.
- Legacy fallback rejection.
- Backup and rollback behavior.
- Android regression testing.

## 23. Open security issues

PQC-HS-AT-001:
Cross-storage atomicity implementation.

PQC-HS-AT-002:
Crash recovery implementation.

PQC-HS-AT-003:
Counter reset prevention.

PQC-HS-AT-004:
Uncertain commit reconciliation.

PQC-HS-AT-005:
Durable M4 release gate.

PQC-HS-AT-006:
Storage rollback protection.

All remain open until implemented
and validated with appropriate evidence.

## 24. Decision limitations

This ADR selects a research architecture.

It does not implement a Room transaction.

It does not establish physical durability
under device power loss.

It does not establish rollback resistance.

It does not establish secure hardware
backing for every Android device.

It does not establish complete memory
zeroization.

It does not constitute an independent
security audit.

Production approval is not granted.
