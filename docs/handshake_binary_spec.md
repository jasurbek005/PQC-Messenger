# Handshake Binary Specification

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Date: 2026-11-28
- Decision reference: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Common header

All messages use a fixed 12-byte header.

| Offset | Field | Size |
|---|---|---|
| 0 | Magic: PQCH | 4 |
| 4 | Version: 0x01 | 1 |
| 5 | Message type | 1 |
| 6 | Suite: 0x0001 | 2 |
| 8 | Payload length | 4 |

All integer fields use unsigned big-endian encoding.

Payload length excludes the common header.

Magic hexadecimal: 50514348

Message types:

- 0x01: INIT
- 0x02: RESPONSE
- 0x03: CONFIRM
- 0x04: ACK

Unknown versions, types and suites are rejected.

## 3. M1 - INIT

Direction: Initiator to Responder.

| Offset | Field | Size |
|---|---|---|
| 0 | Common header | 12 |
| 12 | Initiator nonce / Handshake ID | 32 |
| 44 | Initiator identity public key | 1984 |
| 2028 | Expected responder identity public key | 1984 |
| 4012 | Ephemeral X-Wing public key | 1216 |
| 5228 | Initiator signature | 3373 |

Payload size: 8589 bytes.
Total size: 8601 bytes.

The initiator nonce is generated using SecureRandom.

The nonce is also the provisional handshake ID.

The initiator must generate a fresh ephemeral
X-Wing key pair for each new handshake.

Both identities must be bound to authentication.

Received identity keys do not establish trust
merely because a signature is valid.

## 4. M2 - RESPONSE

Direction: Responder to Initiator.

| Offset | Field | Size |
|---|---|---|
| 0 | Common header | 12 |
| 12 | Handshake ID | 32 |
| 44 | Responder nonce | 32 |
| 76 | X-Wing ciphertext | 1120 |
| 1196 | Responder signature | 3373 |
| 4569 | Responder confirmation MAC | 32 |

Payload size: 4589 bytes.
Total size: 4601 bytes.

The responder nonce is generated using SecureRandom.

Authentication must bind M1 and M2.

The handshake ID must match the pending handshake.

## 5. M3 - CONFIRM

Direction: Initiator to Responder.

| Offset | Field | Size |
|---|---|---|
| 0 | Common header | 12 |
| 12 | Handshake ID | 32 |
| 44 | Initiator confirmation MAC | 32 |

Payload size: 64 bytes.
Total size: 76 bytes.

## 6. M4 - ACK

Direction: Responder to Initiator.

| Offset | Field | Size |
|---|---|---|
| 0 | Common header | 12 |
| 12 | Handshake ID | 32 |
| 44 | Completion MAC | 32 |

Payload size: 64 bytes.
Total size: 76 bytes.

## 7. Size limits

- Header: 12 bytes
- INIT: 8601 bytes
- RESPONSE: 4601 bytes
- CONFIRM: 76 bytes
- ACK: 76 bytes
- Maximum message size: 8601 bytes
- Complete exchange: 13354 bytes

Transport framing and retransmissions are excluded.

## 8. Canonical encoding rules

- Fixed field order.
- Fixed field lengths.
- Exact message-specific payload lengths.
- Reject trailing bytes.
- Reject truncated messages.
- Reject unsupported algorithms and versions.
- Validate lengths before allocation.
- Validate framing before cryptographic operations.
- Do not normalize binary fields.
- Do not accept alternative encodings.
- Prevent mutable input changes after validation.

Transport readers must enforce size limits before
allocating buffers based on untrusted lengths.

## 9. Security boundaries

Handshake magic differs from application magic.

Handshake IDs are not application session IDs.

Handshake replay state must be independent
of application message counters.

Handshake ID collisions and reuse must be
handled by the persistent state machine.

Duplicate messages must not create new sessions
or regenerate cryptographic state.

The protocol must distinguish retransmissions
from new handshake attempts.

Identity public keys are transmitted in cleartext.
Identity privacy is not provided by this draft.

## 10. Open specification requirements

- Exact signature inputs.
- Role-specific signature contexts.
- Staged transcript hashes.
- Exact key schedule.
- Confirmation MAC inputs.
- Completion MAC key separation.
- Application session ID derivation.
- Replay persistence and expiration.
- Duplicate and retransmission policy.
- Crash recovery and rollback assumptions.
- Secret destruction policy.
- Session activation state machine.

No signature or MAC may include itself
in its own authentication input.

This document does not approve a complete
cryptographic protocol.

## 11. Compatibility findings

CT-001: Application AAD version binding.
CT-002: Independent handshake replay state.
CT-003: Strict handshake resource limits.
CT-004: Handshake and application domain separation.
