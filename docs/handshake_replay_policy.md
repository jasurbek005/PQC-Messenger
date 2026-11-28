# Handshake Replay and Retransmission Policy

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Scope

Handshake replay protection is separate
from application message counter protection.

A handshake identifier is not an
application session identifier.

Retransmission must not create new
cryptographic operations or sessions.

## 3. Replay identity

Proposed local registry key:

SHA256(
    ASCII("PQC-Messenger-HS-v1-Replay")
    || U8(local_role)
    || local_identity_public_key
    || peer_identity_public_key
    || handshake_id
)

Role 1 represents initiator.
Role 2 represents responder.

Identity public keys are canonical
1984-byte hybrid public keys.

The handshake identifier is 32 bytes.

All fields have fixed lengths.

The registry key is local metadata.
It is not a new protocol wire field.

Signature bytes must not be used
as the sole replay identity.

## 4. Registry states

ABSENT:
No existing record.

RESERVED:
An admitted authenticated attempt.

CONSUMED:
An authenticated durable installation.

ABORTED:
A terminated attempt with retained
replay protection.

RECOVERY_REQUIRED:
An uncertain persistence outcome.

Consumed or aborted attempts must not
return to RESERVED solely because
cached responses have been deleted.

## 5. Admission

Perform bounded framing and policy checks.

Resolve trusted identities.

Verify the required hybrid signature.

Validate the KEM public key.

Atomically reserve the authenticated
replay identity before encapsulation.

Unauthenticated messages must not
permanently consume authenticated
replay identities.

Concurrent requests for the same
identity must not create multiple
admitted contexts.

A replay registry key is not itself
authentication evidence.

## 6. Message equality

Retain exact immutable authenticated
message bytes for duplicate comparison.

A conflicting message for the same
reserved identity must not replace
the original transcript.

A digest may accelerate lookup but
must not replace required context
and message equality checks.

## 7. Initiator retransmission

WAIT_M2:
Local retry may release exact cached M1.

WAIT_M4:
An exact authenticated M2 duplicate
may trigger cached M3 retransmission.

Local retry may also release cached M3.

ESTABLISHED:
Duplicate M4 must not reinstall
the session or reset counters.

## 8. Responder retransmission

WAIT_M3:
An exact authenticated M1 duplicate
may trigger cached M2 retransmission.

COMMITTING:
Duplicate M3 must not release M4
or start another installation.

ESTABLISHED:
An exact authenticated M3 duplicate
may trigger cached M4 retransmission.

A completed M1 replay must not create
a new responder context.

## 9. Retransmission policy

Recheck current trust policy.

Enforce deadline or completed-response
retention policy as appropriate.

Enforce response rate and resource limits.

Do not repeat signing, encapsulation,
decapsulation or key derivation solely
because of retransmission.

Do not regenerate signatures or MACs
for cached protocol messages.

## 10. Durable consumption

Final replay consumption must coordinate
with authenticated session installation,
counter initialization and the required
responder M4 cache.

A partial write must not permit
session activation or M4 release.

Duplicate completion must not reset
existing application counters.

The sequential reference model does
not establish transaction atomicity.

## 11. Abort and recovery

A confirmed aborted attempt must
release temporary secret material.

Retain sufficient replay protection
to prevent reopening the attempt.

An uncertain commit must not be
treated as a confirmed abort.

RECOVERY_REQUIRED blocks new admission,
blind retry and cached message release
until durable reconciliation.

## 12. Cache eviction

Response cache retention and replay
identity retention are separate policies.

Deleting cached M2 or M4 must not
automatically delete replay protection.

A consumed record without its M4
cache cannot retransmit that response.

It must not regenerate the handshake
or reinstall application keys.

## 13. Retention requirements

Replay record retention must be
bounded by an explicit security policy.

A finite retention period alone
cannot guarantee permanent replay
rejection for signed M1 messages.

Protocol version 1 does not contain
an authenticated timestamp or expiry
field in M1.

Safe replay record deletion therefore
requires a separately justified
freshness or identity-epoch mechanism.

Until that policy is defined, the
reference model does not delete
consumed or aborted replay records.

This is an open production blocker.

## 14. Open integration requirements

- Durable replay registry.
- Atomic uniqueness enforcement.
- Concurrent admission isolation.
- Trust revocation synchronization.
- Persistent exact M4 cache.
- Bounded replay retention policy.
- Safe tombstone retirement.
- Crash and rollback reconciliation.
- Resource limits and rate limiting.
- Authenticated session installation.

## 15. Validation limitations

The Python reference uses an in-memory
sequential registry.

Authentication and durable commit
outcomes are simulated.

Message contents and identities are
public synthetic fixtures.

The model does not execute actual
cryptographic authentication.

The model does not test database
transactions, concurrency or rollback.

No replay retention duration is
approved by this specification.

No production approval is granted.
