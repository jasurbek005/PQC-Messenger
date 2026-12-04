# Handshake Process Ownership V1

Status: PROPOSED
Scope: Linux host research model
Production Android approval: NOT GRANTED
Related requirement: CC-009 (OPEN)

## 1. Security objective

Prevent recovery from aborting reservations
belonging to an active handshake coordinator.

An empty process-local registry does not prove
that another process has no active worker.

A RESERVED replay record without an installation
intent does not prove that its owner is dead.

## 2. Experimental evidence

F.10-C.4: OS exclusive lock capability.
F.10-C.5: Descriptor and inode edge cases.
F.10-C.6: Database identity and path aliases.
F.10-C.9: Platform capability.
F.10-C.10: Cross-process exclusion on ext4.
F.10-C.11: Fork descriptor inheritance.
F.10-C.12: Fork descriptor isolation.

The experiments establish platform behavior,
not integrated coordinator security.

## 3. Threat model

Trusted cooperating application processes.

The database directory must be controlled by
the application ownership boundary.

Malicious privileged processes and arbitrary
same-UID filesystem modification are outside
the proposed advisory-lock guarantee.

Advisory locking cannot prevent non-cooperating
processes from directly modifying SQLite.

## 4. Ownership requirements

OWN-001: Exclusive ownership must be acquired
before authorized coordinator or recovery work.

OWN-002: Lock acquisition failure must fail closed.

OWN-003: Database and lock identity must remain
consistent across participating processes.

OWN-004: Unsupported aliases and multiple
hardlinks must be rejected.

OWN-005: Lock files must not be removed or
replaced during normal ownership lifecycle.

OWN-006: Ownership must remain valid throughout
all authorized coordinator and worker activity.

OWN-007: Ownership release must not occur while
workers or durable operations remain active.

OWN-008: Inherited ownership objects must not
authorize operations in a forked child.

OWN-009: Ownership descriptors must not survive
exec through unintended inheritance.

OWN-010: Child descriptor cleanup must not
explicitly unlock the parent's shared lock.

OWN-011: Recovery must require exclusive
ownership and a verified quiescent lifecycle.

OWN-012: Identity or lifecycle uncertainty
must block recovery.

OWN-013: Ownership must not be inferred from
PID, timeout, or empty registry alone.

OWN-014: Existing installation intent recovery
and replay protection must remain intact.

OWN-015: Recovery must not create sessions,
publish keys, or perform cryptographic work
for an abandoned reservation.

## 5. Candidate mechanism

Linux fcntl.flock with exclusive nonblocking
acquisition and controlled descriptor lifetime.

Use a stable lock file within a trusted
database directory.

O_CLOEXEC is required but does not prevent
descriptor inheritance through fork.

Python register_at_fork is an experimental
mitigation for supported Python fork paths.

Native fork paths, duplicated descriptors,
and inherited coordinator objects require
additional lifecycle restrictions.

## 6. Recovery authorization

Exclusive process ownership is necessary
but not sufficient for orphan recovery.

Recovery must occur before admitting new
handshakes, or under an equivalent verified
quiescent lifecycle boundary.

A recovery operation must verify the exact
reservation identity and durable state.

Reservations with installation intents must
use the existing intent recovery contract.

Replay tombstones must be preserved.

## 7. Required implementation tests

- Independent process exclusion.
- Same-process independent owner exclusion.
- Ownership acquisition failure.
- Normal ownership release.
- SIGKILL ownership release.
- Unsupported path alias rejection.
- Lock identity mismatch detection.
- Forked child authorization rejection.
- Exec descriptor isolation.
- Active worker release rejection.
- Active owner recovery rejection.
- Authorized orphan recovery.
- Recovery idempotence.
- Existing intent protection.
- Replay protection preservation.
- DELETE and WAL regression.

## 8. Limitations

No production Android ownership guarantee.

No protection against arbitrary filesystem
mutation by a malicious privileged actor.

No physical power-loss durability claim.

No claim that path checks alone eliminate
filesystem TOCTOU races.

No automatic orphan recovery is authorized
until implementation and integration tests
satisfy the ownership contract.

CC-009 remains OPEN.
