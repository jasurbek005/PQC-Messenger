# Handshake Signature Specification

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Date: 2026-11-28
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Cryptographic primitive

Use the existing HybridIdentity implementation.

Algorithm: MLDSA65-Ed25519-SHA512
Reference: RFC 10073

Public key size: 1984 bytes.
Signature size: 3373 bytes.

Both component signatures must verify.

No classical-only fallback is permitted.

Pass the exact canonical message bytes to
HybridIdentity without external prehashing.

## 3. Signature contexts

Initiator context:

PQC-Messenger-HS-v1-INIT

Responder context:

PQC-Messenger-HS-v1-RESPONSE

Contexts use exact US-ASCII bytes.

No terminating NUL, newline, whitespace,
normalization or alternative encoding is allowed.

The contexts must be passed through the existing
HybridIdentity context parameter.

## 4. Notation

M1: Complete canonical INIT message.
M2: Complete canonical RESPONSE message.

X[a:b] denotes bytes starting at offset a,
inclusive, and ending at offset b, exclusive.

|| denotes byte concatenation.

B1 = M1[0:5228]
B2 = M2[0:1196]

Header payload lengths describe complete messages,
including their signatures and MAC fields.

Do not rewrite header lengths when constructing
signature inputs.

## 5. Initiator signature

Signature input:

B1

Input size: 5228 bytes.

Included fields:

- Complete common header.
- Handshake ID.
- Initiator identity public key.
- Expected responder identity public key.
- Ephemeral X-Wing public key.

Signature construction:

SigI = HybridSign(skI, B1, contextI)

Complete message:

M1 = B1 || SigI

Total M1 size: 8601 bytes.

The signature does not include itself.

## 6. Responder verification of M1

Before encapsulation:

1. Validate canonical message framing.
2. Validate protocol version and suite.
3. Validate expected responder identity.
4. Resolve trusted initiator identity.
5. Compare transmitted and trusted identity keys.
6. Apply handshake replay and resource policy.
7. Verify both signature components.
8. Validate the ephemeral KEM public key.

Invalid authentication must not activate
or replace an existing session.

Replay reservations and authenticated state
transitions must follow the state specification.

## 7. Responder signature

Signature input:

M1 || B2

Input size: 9797 bytes.

The complete M1 includes the initiator signature.

B2 includes:

- Complete common header.
- Handshake ID.
- Responder nonce.
- X-Wing ciphertext.

Signature construction:

SigR = HybridSign(skR, M1 || B2, contextR)

Signed response prefix:

S2 = B2 || SigR

S2 size: 4569 bytes.

Complete response:

M2 = S2 || MacR

Total M2 size: 4601 bytes.

MacR is defined by the key confirmation
and key schedule specifications.

Neither SigR nor MacR is included in
the responder signature input.

## 8. Initiator verification of M2

Before decapsulation:

1. Validate canonical message framing.
2. Validate protocol version and suite.
3. Locate the matching pending handshake.
4. Verify the handshake ID.
5. Use the original immutable M1 bytes.
6. Resolve the expected trusted responder key.
7. Verify both responder signature components.
8. Apply state and replay policy.

After successful authentication:

- Perform KEM decapsulation.
- Derive confirmation keys.
- Verify responder confirmation.
- Continue only on successful verification.

The KEM shared secret alone is not proof
of peer identity or key confirmation.

## 9. Identity trust policy

Received public keys are not trust anchors.

A valid signature proves possession of a
corresponding signing key under the assumed
security of the signature construction.

It does not independently establish the
real-world identity of its owner.

Both peer identity keys must be trusted
through an authenticated external mechanism.

Reject unexpected identity replacement.

Trust bootstrap, persistence, rotation and
revocation remain separate requirements.

## 10. Canonical input ownership

Retain exact authenticated message bytes.

Do not reconstruct M1 from mutable objects
after signature verification.

Defensively copy externally supplied arrays.

Do not expose mutable authenticated buffers.

Use the same validated bytes for signature
verification and transcript construction.

Reject trailing or truncated data.

## 11. Retransmission policy

Retransmit the original authenticated bytes.

Do not regenerate signatures or ephemeral
keys for the same handshake attempt.

Signature bytes are not replay identifiers.

The same handshake ID with conflicting
message bytes must not replace pending state.

Exact duplicate processing must be idempotent.

Detailed persistence and expiration policies
remain subject to the state machine design.

## 12. Planned adversarial tests

SIG-01: Valid initiator signature.
SIG-02: Valid responder signature.
SIG-03: Modified initiator identity.
SIG-04: Modified expected responder identity.
SIG-05: Modified ephemeral KEM public key.
SIG-06: Modified handshake ID.
SIG-07: Modified responder nonce.
SIG-08: Modified KEM ciphertext.
SIG-09: Modified protocol version.
SIG-10: Modified cipher suite.
SIG-11: Modified message type.
SIG-12: Modified payload length.
SIG-13: Wrong signature context.
SIG-14: Wrong trusted identity.
SIG-15: Invalid ML-DSA component.
SIG-16: Invalid Ed25519 component.
SIG-17: Responder signature bound to wrong M1.
SIG-18: Mutable input modification.
SIG-19: Conflicting handshake ID reuse.
SIG-20: Untrusted but validly signed identity.

Tests are planned, not executed.

## 13. Open security requirements

- Transcript hash stages.
- Key confirmation MAC inputs.
- Key schedule and domain separation.
- Identity trust implementation.
- Persistent replay protection.
- Atomic session activation.
- Crash recovery and rollback protection.
- Independent protocol security analysis.

This specification is not a security proof.
