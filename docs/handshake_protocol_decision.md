# Authenticated Hybrid Handshake — Architecture Decision

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Date: 2026-11-28
- Development day: 21
- Decision ID: ADR-HS-001
- Decision status: Accepted for research prototype
- Production approval: Not granted
- Independent security review: Pending
- Baseline commit: 4956d3c
- Baseline regression: 387/387

## 2. Context

PQC Messenger requires authenticated hybrid
post-quantum session establishment.

Existing cryptographic primitives have been
implemented and tested independently.

Primitive-level validation does not establish
integrated handshake security.

## 3. Alternatives considered

### Option A: Interactive handshake first

Use ephemeral X-Wing key establishment,
composite identity signatures, transcript binding
and explicit mutual key confirmation.

Advantages:

- Compatible with existing cryptographic modules.
- Does not initially require a prekey directory.
- Smaller initial implementation scope.
- Supports focused adversarial testing.

Limitations:

- Requires interactive participation.
- Does not provide offline session initiation.
- Requires independent protocol security review.

### Option B: Asynchronous handshake first

Develop a PQXDH-inspired architecture with
authenticated prekey publication and consumption.

Advantages:

- Supports offline session initiation.
- Suitable for asynchronous messaging.

Limitations:

- Requires additional backend infrastructure.
- Requires atomic one-time prekey consumption.
- Requires prekey expiration and rotation.
- Active post-quantum authentication remains
  a separate protocol design requirement.

## 4. Accepted decision

Option A is accepted by the project owner.

The first implementation shall be an interactive
authenticated hybrid handshake research prototype.

Option B remains a candidate for subsequent
asynchronous protocol development.

This decision does not remove the original
offline encrypted delivery requirement.

## 5. Proposed cryptographic suite

- Hybrid KEM: X-Wing
- PQ component: ML-KEM-768
- Classical component: X25519
- Identity: MLDSA65-Ed25519-SHA512
- Composite signature reference: RFC 10073
- Transcript hash: SHA-512
- KDF: HKDF-SHA256
- Confirmation: HMAC-SHA256
- Application AEAD: AES-256-GCM

The X-Wing reference is Internet-Draft version 11.

Exact suite identifiers and encodings remain
subject to the protocol specification.

## 6. Proposed handshake flow

M1: INIT
Initiator sends an ephemeral KEM public key
and authenticated initiation data.

M2: RESPONSE
Responder sends the KEM ciphertext,
authentication evidence and key confirmation.

M3: CONFIRM
Initiator sends explicit key confirmation.

M4: ACK
Responder sends authenticated completion evidence.

This is a conceptual message flow, not an
approved wire protocol.

## 7. Mandatory security policy

- Authenticate both intended peer identities.
- Bind participant identities and roles.
- Bind protocol version and algorithm selection.
- Bind ephemeral public keys and ciphertexts.
- Generate fresh ephemeral KEM keys per handshake.
- Prevent silent classical-only fallback.
- Reject malformed and oversized messages.
- Reject invalid signatures and confirmation MACs.
- Prevent replay and unsafe session identifier reuse.
- Separate confirmation and application keys.
- Disable 0-RTT application data.
- Do not reuse identity keys as KEM keys.
- Do not log private keys or shared secrets.
- Do not activate unauthenticated sessions.

All HS-01 through HS-15 requirements remain
applicable according to their defined scope.

## 8. Session activation gate

Session activation requires:

1. Trusted peer identity.
2. Valid authentication evidence.
3. Valid transcript binding.
4. Valid protocol and algorithm policy.
5. Required explicit key confirmation.
6. Valid replay and state transition checks.
7. Successful secure persistence.

The existing createSession API does not
independently enforce these requirements.

Production integration must prevent bypass
of the authenticated activation gate.

Completion and acknowledgement loss must
be handled by the state machine.

Simultaneous activation is not guaranteed.

## 9. Open security findings

HC-001: Session activation gate integration.
HC-002: Private identity key persistence.
HC-003: HKDF API compatibility.
HC-004: Ephemeral private key lifecycle.
HC-005: Replay and activation atomicity.
HC-006: Ratchet initialization integration.

PQC-KV-001 remains unresolved.

Additional open issues:

- Identity trust bootstrap and revocation.
- Persistent state rollback.
- Resource exhaustion protection.
- JVM secret zeroization limitations.
- Classical and post-quantum forward secrecy.
- Independent protocol security analysis.

## 10. Deferred functionality

- Offline session initiation.
- Authenticated prekey directory.
- Atomic one-time prekey consumption.
- Post-quantum ratchet integration.
- Post-compromise security.
- Group and multi-device sessions.

## 11. Implementation sequence

11.5: Canonical transcript specification.
11.6: Handshake key schedule.
11.7: Handshake state machine.
11.8: Kotlin implementation.
11.9: Adversarial security tests.
11.10: Full regression and backup.

## 12. Production restrictions

The prototype must not be presented as a
standardized or independently audited protocol.

No integrated E2EE, forward secrecy or
post-compromise security claim is approved
by this decision alone.

Production use requires additional analysis,
implementation validation and independent review.
