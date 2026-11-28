# Handshake Transcript Specification

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Date: 2026-11-28
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. References

- RFC 8446: Transcript and Finished construction.
- RFC 5869: HKDF.
- RFC 9180: Context binding and key separation.
- NIST SP 800-227: Key confirmation guidance.
- RFC 10073: Composite identity signatures.

These references inform the design.

This custom handshake is not TLS, HPKE or PQXDH.

## 3. Hash primitive

Algorithm: SHA-512.

Output length: 64 bytes.

The transcript domain is the exact ASCII string:

PQC-Messenger-HS-v1-Transcript

Domain length: 30 bytes.

No terminating NUL or newline is included.

Define:

H(stage, X) = SHA512(DOMAIN || U8(stage) || X)

U8 is an unsigned single-byte encoding.

Stage identifiers are fixed by this specification.

## 4. Canonical message notation

M1: Complete INIT, 8601 bytes.
M2: Complete RESPONSE, 4601 bytes.
M3: Complete CONFIRM, 76 bytes.
M4: Complete ACK, 76 bytes.

S2 = M2[0:4569]

S2 includes the responder signature but
excludes the responder confirmation MAC.

P3 = M3[0:44]
P4 = M4[0:44]

P3 and P4 include their complete headers
and handshake identifiers but exclude MACs.

Header lengths always describe complete messages.

Byte ranges use inclusive start and exclusive end.

## 5. Transcript stages

TH1 = H(0x01, M1)

TH2 = H(0x02, M1 || S2)

TH3 = H(0x03, M1 || M2)

TH4 = H(0x04, M1 || M2 || M3)

TH5 = H(0x05, M1 || M2 || M3 || M4)

Every transcript hash has a length of 64 bytes.

Transcript payload lengths:

- TH1: 8601 bytes.
- TH2: 13170 bytes.
- TH3: 13202 bytes.
- TH4: 13278 bytes.
- TH5: 13354 bytes.

Hash inputs additionally include the
30-byte domain and one-byte stage identifier.

## 6. Responder confirmation

Use a dedicated responder confirmation key.

MacR = HMAC-SHA256(K_confirm_R, TH2)

M2 = S2 || MacR

MacR length: 32 bytes.

The responder confirmation MAC does not
include itself in its authentication input.

TH2 binds both identity signatures,
both nonces and the KEM ciphertext.

## 7. Initiator confirmation

Use a dedicated initiator confirmation key.

MacI = HMAC-SHA256(K_confirm_I, TH3 || P3)

M3 = P3 || MacI

MacI length: 32 bytes.

The complete M3 header and handshake ID
are included in its authentication input.

## 8. Responder completion

Use a dedicated responder completion key.

MacA = HMAC-SHA256(K_ack_R, TH4 || P4)

M4 = P4 || MacA

MacA length: 32 bytes.

The completion key must be distinct from
the responder confirmation key.

M4 does not prove that the initiator has
received M4 or activated its local session.

## 9. Key schedule dependency

Confirmation and completion keys must
be derived using TH2 or earlier inputs.

They must not depend on TH3, TH4 or TH5.

The application key schedule may use TH5.

Application keys must be separate from
all confirmation and completion keys.

Exact HKDF labels, salt construction,
session ID derivation and key lifetimes
are defined in the key schedule specification.

## 10. Transcript validation

Validate canonical framing before hashing.

Use the exact validated message bytes.

Do not rewrite headers or payload lengths.

Do not normalize binary fields.

Do not accept alternative encodings.

Do not hash mutable externally owned arrays.

Use immutable snapshots of authenticated messages.

A transcript hash alone is not authentication.

Verify signatures and MACs before accepting
authenticated state transitions.

Use constant-time comparison for MAC verification.

## 11. Transcript retention

Retain only the transcript data required
by the current handshake state.

Exact retransmissions must reuse the
original authenticated message bytes.

Do not regenerate signatures or MACs
for an existing handshake attempt.

Do not persist raw shared secrets in logs.

Pending state retention must be bounded.

Crash recovery and duplicate processing
are defined by the state machine.

## 12. Activation constraints

The responder may construct M4 and TH5
after verifying the initiator confirmation.

M4 must not be released as completion
evidence before the required responder
persistence operation succeeds.

The initiator must verify M4 before
activating its local session.

Both parties must enforce identity trust,
replay checks and persistence requirements.

Application key derivation alone does
not authorize session activation.

Simultaneous activation is not guaranteed.

## 13. Planned transcript tests

THASH-01: Valid transcript agreement.
THASH-02: Correct SHA-512 output length.
THASH-03: Domain separation.
THASH-04: Stage separation.
THASH-05: Modified M1 header.
THASH-06: Modified initiator identity.
THASH-07: Modified responder identity.
THASH-08: Modified ephemeral KEM key.
THASH-09: Modified initiator signature.
THASH-10: Modified responder nonce.
THASH-11: Modified KEM ciphertext.
THASH-12: Modified responder signature.
THASH-13: Modified responder MAC.
THASH-14: Modified initiator MAC.
THASH-15: Modified completion MAC.
THASH-16: Reordered messages.
THASH-17: Truncated transcript.
THASH-18: Appended transcript bytes.
THASH-19: Mutable input isolation.
THASH-20: Exact retransmission agreement.

These tests are planned, not executed.

## 14. Open security requirements

- Exact HKDF key schedule.
- Session identifier derivation.
- Persistent replay protection.
- Trusted identity management.
- Atomic activation and crash recovery.
- Secret lifecycle and zeroization.
- Independent protocol security review.

This specification does not establish
formal handshake security.
