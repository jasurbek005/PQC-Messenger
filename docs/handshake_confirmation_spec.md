# Handshake Confirmation MAC Specification

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. MAC primitive

HMAC-SHA256.

Key length: 32 bytes.
Tag length: 32 bytes.

No tag truncation is permitted.

## 3. Dedicated confirmation keys

K_confirm_R = Expand(PRK, Info(0x01, TH2), 32)

K_confirm_I = Expand(PRK, Info(0x02, TH2), 32)

K_ack_R = Expand(PRK, Info(0x03, TH2), 32)

Info encoding follows handshake_key_labels.md.

Confirmation keys are not application keys.

## 4. Responder confirmation

MacR = HMAC-SHA256(K_confirm_R, TH2)

Input length: 64 bytes.
Tag length: 32 bytes.
Tag offset in M2: 4569.

M2 = S2 || MacR

The initiator must verify the responder
identity signature before decapsulation
and confirmation processing.

## 5. Initiator confirmation

P3 = M3[0:44]

MacI = HMAC-SHA256(K_confirm_I, TH3 || P3)

Input length: 108 bytes.
Tag length: 32 bytes.
Tag offset in M3: 44.

M3 = P3 || MacI

The initiator may construct M3 only after
successful responder authentication and
confirmation verification.

## 6. Responder completion

P4 = M4[0:44]

MacA = HMAC-SHA256(K_ack_R, TH4 || P4)

Input length: 108 bytes.
Tag length: 32 bytes.
Tag offset in M4: 44.

M4 = P4 || MacA

The responder may construct M4 only after
successful initiator confirmation.

Release of M4 requires the responder
persistence gate defined by the state machine.

## 7. Verification requirements

Validate canonical framing before MAC processing.

Validate expected message type and handshake ID.

Validate the current handshake state.

Require exactly 32-byte keys and tags.

Compare expected and received MAC values
using a constant-time comparison primitive.

For Kotlin, use MessageDigest.isEqual
with validated equal-length tags.

Do not use ordinary array equality for
secret-dependent MAC comparison.

A failed MAC must not activate a session
or advance authenticated protocol state.

Do not expose detailed secret-dependent
verification errors to remote peers.

## 8. Replay and retransmission

A valid MAC does not establish freshness alone.

Exact retransmissions must reuse original bytes.

Persistent replay checks remain mandatory.

Do not derive a new session from duplicate
confirmation or completion messages.

Conflicting messages must not replace
authenticated pending state.

## 9. Secret lifecycle

Clear temporary expected MAC buffers
after verification where applicable.

Release each confirmation key when it is
no longer required by the protocol state.

Cache authenticated message bytes rather
than retaining keys solely for retransmission.

Clear all owned secret buffers on abort.

Provider-internal secret destruction is
not guaranteed by JVM array cleanup.

## 10. Validation scope

Reference validation includes:

- RFC 4231 HMAC-SHA256 test case 1.
- Positive MAC verification.
- Individual MAC bit mutations.
- Individual MAC input bit mutations.
- Individual MAC key bit mutations.
- Invalid key and tag lengths.
- Cross-role substitutions.
- CONFIRM and ACK type substitutions.
- Transcript mutation propagation.

Synthetic fixtures are not valid signed
or KEM-authenticated handshakes.

This specification is not a formal proof.

Kotlin implementation and independent
protocol review remain pending.
