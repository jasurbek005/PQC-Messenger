# Handshake Key Schedule Security Review

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Preliminary internal design review
- Production approval: Not granted

## 2. Review scope

Review the canonical transcript, HKDF extraction,
domain-separated expansion, confirmation MACs,
application traffic keys, session identifiers
and intended secret ownership boundaries.

## 3. Reference evidence

The consolidated Python reference contains
17 unittest methods.

The alternate calculation path reconstructs
the fixture without importing reference_v1.

It independently expresses HMAC using
SHA-256 inner and outer padding.

Both calculation paths share the Python
hashlib backend.

This is not an independent external audit.

## 4. Dependency review

Confirmation keys depend on TH2.

M2 confirmation authenticates TH2.
M3 confirmation authenticates TH3 and P3.
M4 confirmation authenticates TH4 and P4.

Application traffic keys depend on TH5.

The application root depends on TH2.

No confirmation key depends on the MAC
that it is required to generate.

The reviewed dependency graph is acyclic.

The graph is a design model, not an
implementation or formal protocol proof.

## 5. Reference-supported requirements

- RFC 5869 HKDF compatibility.
- Canonical key derivation information.
- Dedicated confirmation key derivation.
- Directional application key derivation.
- Final transcript binding.
- Deterministic session identifier encoding.
- Confirmation MAC fixture agreement.
- Canonical frame fixture agreement.

These results apply to synthetic fixtures.

## 6. Secret lifecycle limitations

Owned mutable buffer cleanup is best-effort.

Python lifecycle tests do not establish
JVM or provider-internal zeroization.

PQC-KV-001 remains unresolved.

Identity private key persistence and
ephemeral private key lifecycle remain open.

## 7. Integration blockers

KS-AUD-001:
Authenticated installation boundary missing.

KS-AUD-002:
Persistent replay and activation atomicity
not yet specified or implemented.

KS-AUD-003:
Existing directional session creation
performs a different key derivation.

KS-AUD-004:
Secret ownership and provider cleanup
require implementation review.

KS-AUD-005:
AES-GCM nonce lifecycle and packet
version binding require integration review.

KS-AUD-006:
Identity trust, revocation and secure
private key persistence remain open.

KS-AUD-007:
Forward secrecy depends on correct
ephemeral key lifecycle and authentication.

KS-AUD-008:
Ratchet initialization and post-compromise
security remain unimplemented.

KS-AUD-009:
Independent protocol security analysis
has not been completed.

KS-AUD-010:
Low-level reference functions do not
enforce authenticated protocol state.

## 8. State machine requirements

The next design phase must define:

- Separate initiator and responder states.
- Valid transitions and message ordering.
- Identity authentication gates.
- Confirmation verification gates.
- Duplicate and conflicting message handling.
- Handshake timeout and resource limits.
- Persistent replay reservation and consumption.
- Atomic activation and crash recovery.
- Secret ownership during state transitions.
- Exact authenticated retransmission behavior.

## 9. Review conclusion

The key schedule is ready for further
research state machine design.

This is a conditional design milestone.

No production handshake is approved.

No actual E2EE session was established.

No new Android regression result is claimed.

All integration blockers remain open
until supported by implementation evidence.
