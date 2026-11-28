# Handshake Application Keys and Session Identifier

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Application root

K_app_root = HKDF-Expand(
    PRK, Info(0x04, TH2), 32
)

The application root is not a traffic key.

It must not be used for confirmation MACs.

## 3. Application traffic keys

K_I2R = HKDF-Expand(
    K_app_root, Info(0x05, TH5), 32
)

K_R2I = HKDF-Expand(
    K_app_root, Info(0x06, TH5), 32
)

Both keys have a length of 32 bytes.

The intended traffic cipher is AES-256-GCM.

Nonce and authenticated packet policies
remain subject to integration review.

## 4. Directional mapping

Initiator:
- Send key = K_I2R
- Receive key = K_R2I

Responder:
- Send key = K_R2I
- Receive key = K_I2R

Reject unsupported role values.

## 5. Session identifier

Exact US-ASCII domain:

PQC-Messenger-HS-v1-SessionID

Domain length: 29 bytes.

SID = SHA256(SessionDomain || TH5)

The binary identifier is 32 bytes.

Encode it as exactly 64 lowercase
hexadecimal ASCII characters.

Do not include prefixes or separators.

Reject noncanonical session identifiers
at the authenticated session boundary.

The session identifier is public.

It is not a secret or proof of authentication.

## 6. Session identifier policy

Handshake ID and session ID are separate.

Handshake ID identifies a pending attempt.

Session ID identifies the final transcript.

Never use the session ID as a replay
protection mechanism by itself.

Reject conflicting session identifier reuse.

An exact completed handshake retransmission
must not reset counters or replace keys.

## 7. Activation requirements

Application key derivation does not authorize
session activation.

Responder:

- Verify trusted initiator identity.
- Verify initiator signature.
- Verify M3 confirmation.
- Construct the exact M4 message.
- Compute TH5 and application keys.
- Complete required persistent state changes.
- Release the cached M4 only after commit.

Initiator:

- Verify trusted responder identity.
- Verify responder signature.
- Verify M2 confirmation.
- Verify M4 completion MAC.
- Compute TH5 and application keys.
- Complete required persistent state changes.

The precise transactional activation and
crash recovery rules remain pending.

Simultaneous activation is not guaranteed.

## 8. Existing session integration

Do not pass K_I2R or K_R2I to the existing
createSession API as a new shared secret.

That API would perform another derivation.

Do not silently change existing legacy
directional key derivation behavior.

Introduce an authenticated installation
boundary for the new directional keys.

The storage interface must not bypass
the handshake authentication gate.

## 9. Secret lifecycle

Erase owned application root buffers
after traffic key derivation when possible.

Erase temporary traffic key buffers after
successful ownership transfer or failure.

Do not retain PRK for application messaging.

Do not log real secret key values.

JVM and provider-internal secret erasure
cannot be guaranteed by array cleanup.

## 10. Validation scope

Reference validation covers:

- Previous confirmation fixture agreement.
- Application key derivation.
- Directional role mapping.
- Canonical session ID encoding.
- Transcript mutation propagation.
- Application root mutations.
- Invalid input rejection.

Mutation tests exercise derivation only.

They do not authorize acceptance of
modified or unauthenticated messages.

No real session is activated by these tests.

## 11. Open requirements

- Authenticated session installation.
- Persistent replay and rollback protection.
- Atomic session and counter initialization.
- AES-GCM nonce lifecycle.
- Application packet version binding.
- Identity trust and revocation.
- Ratchet initialization and post-compromise security.
- Independent protocol security analysis.
