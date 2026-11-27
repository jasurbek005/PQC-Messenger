# Authenticated Handshake Threat Model

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Date: 2026-11-27
- Development day: 20
- Methodology: STRIDE
- Status: Draft
- Protocol selection: Pending
- Independent security review: Pending

## 2. Scope

This document defines security requirements for
authenticated one-to-one session establishment.

The handshake must support the project's
post-quantum security objectives.

Offline session establishment must be evaluated
against the existing MVP requirements.

Group messaging, media calls, account recovery
and multi-device synchronization are excluded
from the initial handshake implementation.

No custom wire protocol is approved by this document.

## 3. Existing cryptographic foundation

Implemented and tested components:

- ML-KEM-768
- X25519
- X-Wing hybrid KEM
- ML-DSA-65
- Ed25519
- MLDSA65-Ed25519-SHA512 composite signatures
- HKDF-SHA256
- AES-256-GCM
- Directional session key management
- Persistent replay protection
- Secure packet encoding

Baseline regression: 387/387 tests passed.

Component validation does not establish
integrated protocol security.

## 4. Protected assets

HA-01: Long-term identity private keys.
HA-02: Ephemeral KEM private keys.
HA-03: One-time prekey private material.
HA-04: KEM shared secrets.
HA-05: Handshake transcript and state.
HA-06: Handshake confirmation keys.
HA-07: Directional session encryption keys.
HA-08: Trusted contact identity records.
HA-09: Replay and prekey consumption state.
HA-10: Protocol version and algorithm policy.

## 5. Threat actors

HTA-01: Passive network observer.
HTA-02: Active network attacker.
HTA-03: Malicious or compromised relay server.
HTA-04: Malicious key directory.
HTA-05: Malicious registered peer.
HTA-06: Future quantum-capable attacker.
HTA-07: Attacker with stolen device data.
HTA-08: Attacker exploiting dependencies.

## 6. Adversary capabilities

The adversary may:

- Observe and record network traffic.
- Modify, inject, delay or drop messages.
- Replay previously captured handshakes.
- Reorder handshake messages.
- Substitute directory-provided public keys.
- Advertise unsupported algorithms.
- Supply malformed public keys and ciphertexts.
- Attempt to exhaust computational resources.
- Attempt to restore stale persistent state.
- Compromise long-term keys after a session.
- Compromise session state at a defined time.

Security guarantees must distinguish passive
recording, active attacks and endpoint compromise.

## 7. Trust boundaries

HTB-01: Initiator to relay server.
HTB-02: Responder to relay server.
HTB-03: Client to public key directory.
HTB-04: Handshake parser to cryptographic core.
HTB-05: Cryptographic core to persistent storage.
HTB-06: Application to Android OS and Keystore.
HTB-07: User to contact identity verification.
HTB-08: Handshake state to secure chat engine.

The relay and key directory are not trusted
with message confidentiality or peer authentication.

TLS is required for client-server transport,
but is not a substitute for end-to-end authentication.

## 8. Security assumptions

- SecureRandom provides suitable randomness.
- Selected cryptographic primitives satisfy
  their documented security assumptions.
- Dependency versions are controlled and reviewed.
- Trusted identity verification is meaningful.
- Endpoints are uncompromised during operations
  for which endpoint security is assumed.

A fully compromised endpoint may expose
plaintext and private cryptographic material.

## 9. STRIDE threat analysis

| ID | Threat | STRIDE | Risk |
|---|---|---|---|
| HT-01 | Identity impersonation | Spoofing | Critical |
| HT-02 | Man-in-the-middle | Spoofing/Tampering | Critical |
| HT-03 | Public key substitution | Tampering | Critical |
| HT-04 | Algorithm downgrade | Tampering | Critical |
| HT-05 | Handshake replay | Tampering | High |
| HT-06 | Unknown key-share | Spoofing | High |
| HT-07 | Reflection attack | Spoofing | High |
| HT-08 | Session secret disclosure | Information Disclosure | Critical |
| HT-09 | Malicious key directory | Spoofing/Tampering | Critical |
| HT-10 | Resource exhaustion | Denial of Service | High |
| HT-11 | Persistent state rollback | Tampering | High |
| HT-12 | Quantum cryptanalysis | Information Disclosure/Spoofing | Critical |
| HT-13 | Unauthorized session activation | Elevation of Privilege | Critical |
| HT-14 | Missing security event evidence | Repudiation | Medium |
| HT-15 | Prekey reuse or depletion | Tampering/Denial of Service | High |

Risk classifications are preliminary.

## 10. Mandatory handshake requirements

### HS-01: Mutual identity authentication

Both participants must authenticate the intended
peer identity using a reviewed trust mechanism.

Signature validity alone does not establish trust.

### HS-02: Post-quantum key establishment

The selected protocol must define its classical
and post-quantum security assumptions.

Post-quantum confidentiality and authentication
must be evaluated separately.

### HS-03: MITM resistance

An attacker must not establish independent
sessions while impersonating trusted peers.

### HS-04: Transcript binding

Authenticate protocol-relevant fields using
an unambiguous transcript representation.

Bind identities, roles, versions, algorithms,
public keys and ciphertexts where applicable.

### HS-05: Downgrade protection

Authenticate algorithm selection.

No silent classical-only fallback is permitted.

### HS-06: Replay protection

Reject previously accepted handshake instances.

Define persistent replay state and atomic
one-time prekey consumption where applicable.

Do not use signature bytes as the sole replay ID.

### HS-07: Mutual key confirmation

Define explicit confirmation of key possession
and agreement on the authenticated transcript.

Session activation must follow the selected
protocol's reviewed confirmation rules.

Offline initiation may require a pending state.

### HS-08: Unknown key-share protection

Bind both participant identities and roles
to the authenticated session.

### HS-09: Session uniqueness

Define unique session identifiers and prevent
unsafe session identifier reuse.

### HS-10: Forward secrecy

Define compromise scenarios and ephemeral
key deletion requirements.

Evaluate classical and post-quantum forward
secrecy separately.

### HS-11: Key separation

Separate handshake confirmation keys from
application encryption keys.

Separate initiator and responder directions.

Do not reuse signing keys as KEM keys.

### HS-12: Secure failure handling

Reject malformed inputs and invalid states.

Do not activate a session after failed
authentication or key confirmation.

Avoid sensitive error disclosure and logging.

### HS-13: Resource exhaustion protection

Bound message sizes and concurrent handshakes.

Define rate limits, expiration and resource quotas.

### HS-14: Secure state persistence

Define atomic state transitions, crash recovery,
duplicate handling and rollback assumptions.

Do not restore stale state as an active session
without a reviewed recovery mechanism.

### HS-15: Identity trust and revocation

Define initial contact verification, identity
pinning, key changes and revocation.

Do not silently trust replacement identity keys.

## 11. Offline handshake requirements

The selected asynchronous protocol must define:

- Authenticated prekey publication.
- Signed prekey expiration and rotation.
- One-time prekey consumption.
- Concurrent prekey retrieval behavior.
- Prekey depletion handling.
- Replay protection.
- Delayed message processing.
- Initial message authentication.
- Session confirmation timing.
- Malicious directory behavior.

An interactive prototype must not be presented
as satisfying offline initiation requirements.

## 12. Session activation security gate

The secure chat engine must not receive an
active authenticated session until the selected
protocol's authentication and confirmation
requirements are satisfied.

Required checks include:

- Trusted peer identity.
- Valid authentication evidence.
- Valid protocol version and algorithm policy.
- Correct transcript binding.
- Correct key confirmation state.
- Valid replay and session state.
- Successful secure key persistence.

No unauthenticated or plaintext fallback.

## 13. Planned adversarial tests

| ID | Test scenario |
|---|---|
| HTEST-01 | Valid authenticated session |
| HTEST-02 | Initiator identity substitution |
| HTEST-03 | Responder identity substitution |
| HTEST-04 | KEM public key substitution |
| HTEST-05 | Ciphertext modification |
| HTEST-06 | Transcript modification |
| HTEST-07 | Protocol downgrade |
| HTEST-08 | Algorithm substitution |
| HTEST-09 | Handshake replay |
| HTEST-10 | Unknown key-share |
| HTEST-11 | Role reflection |
| HTEST-12 | Invalid key confirmation |
| HTEST-13 | Missing key confirmation |
| HTEST-14 | Duplicate session identifier |
| HTEST-15 | Invalid state transition |
| HTEST-16 | Malformed message parsing |
| HTEST-17 | Oversized handshake message |
| HTEST-18 | Concurrent duplicate processing |
| HTEST-19 | Interrupted state persistence |
| HTEST-20 | Untrusted identity replacement |
| HTEST-21 | Expired prekey |
| HTEST-22 | One-time prekey reuse |
| HTEST-23 | Prekey depletion |
| HTEST-24 | Directional key separation |
| HTEST-25 | Failure without session activation |

These are planned test scenarios, not
implemented or passed instrumentation tests.

## 14. Open security questions

HQ-01: Interactive or asynchronous protocol selection.
HQ-02: Active post-quantum authentication model.
HQ-03: Identity verification and trust bootstrap.
HQ-04: Private identity key storage.
HQ-05: Prekey storage and atomic consumption.
HQ-06: Canonical transcript encoding.
HQ-07: Handshake key schedule.
HQ-08: Explicit key confirmation design.
HQ-09: Classical and PQ forward secrecy.
HQ-10: Post-compromise security and ratchet selection.
HQ-11: Persistent state rollback resistance.
HQ-12: Dependency temporary secret lifecycle.
HQ-13: Independent protocol security review.

## 15. Residual risks

- Endpoint compromise.
- Traffic analysis and metadata exposure.
- Malicious relay denial of service.
- User identity verification mistakes.
- Dependency vulnerabilities.
- JVM secret zeroization limitations.
- Unresolved PQC-KV-001 finding.

## 16. References

Internal:

- docs/requirements.md
- docs/architecture.md
- docs/threat_model.md
- docs/security_decisions.md
- docs/hybrid_identity_security.md
- docs/kem_security_audit.md

External research:

- Signal X3DH specification
- Signal PQXDH specification
- Signal Double Ratchet specification
- RFC 7748
- RFC 5869
- RFC 8446
- RFC 9180
- RFC 10073
- NIST FIPS 203
- NIST SP 800-227
- draft-connolly-cfrg-xwing-kem-11

The X-Wing reference is an Internet-Draft.

## 17. Review policy

Review this threat model after protocol selection,
transcript design, key schedule design, storage
design and state machine implementation.

Production approval requires additional security
analysis and independent review.

No integrated E2EE security claim is made.
