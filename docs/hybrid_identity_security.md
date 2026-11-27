# PQC Messenger — Hybrid Identity Security

Date: 2026-11-27
Status: Implemented primitive; protocol integration pending
Algorithm: MLDSA65-Ed25519-SHA512
Reference: RFC 10073
OID: 1.3.6.1.5.5.7.6.48
Dependency: Bouncy Castle 1.83

## 1. Purpose

Provide composite digital signatures for future
authenticated post-quantum key establishment.

This module is a signature primitive, not a complete
authenticated messaging protocol.

## 2. Cryptographic construction

Components:

- ML-DSA-65
- Pure Ed25519
- SHA-512 prehash
- Independent component key generation
- Strict AND verification

Prepared message:

    M' = Prefix || Label || len(ctx) || ctx || SHA512(M)

Prefix:

    CompositeAlgorithmSignatures2025

Label:

    COMPSIG-MLDSA65-Ed25519-SHA512

The context length is encoded as one unsigned byte.

ML-DSA signs the prepared message using Label as
its internal signing context.

Ed25519 signs the same prepared message using
pure Ed25519 mode.

Both component signatures must verify.

## 3. Encoding

Raw public key:

    ML-DSA-65 public key || Ed25519 public key

Raw signature:

    ML-DSA-65 signature || Ed25519 signature

| Parameter | Bytes |
|---|---:|
| ML-DSA-65 public key | 1952 |
| Ed25519 public key | 32 |
| Composite public key | 1984 |
| ML-DSA-65 signature | 3309 |
| Ed25519 signature | 64 |
| Composite signature | 3373 |
| Composite private seed format | 64 |
| Maximum application context | 255 |

Private seed import and export are not implemented.

## 4. Android implementation

Production class:

    HybridIdentity.kt

Implementation uses Bouncy Castle lightweight
cryptographic primitives.

The global Android security provider registry
must not be modified.

Composite component keys are encapsulated behind
sealed interfaces and private implementations.

No standalone component signing API is exposed.

No downgrade or single-component fallback is allowed.

## 5. Security findings

### PQC-HI-001: Context length validation

Observed:

JCA composite signing and verification accepted
contexts exceeding 255 bytes in JVM experiments.

Mitigation:

Production signing rejects oversized contexts.
Production verification returns false.

Status: Mitigated in tested production paths.

### PQC-HI-002: Malformed signature lengths

Observed:

Short malformed signatures caused runtime exceptions
in JCA composite verification experiments.

Mitigation:

Production verification checks the exact composite
signature length before processing.

Status: Mitigated in tested production paths.

### PQC-HI-003: Android provider compatibility

Observed:

Android system BC and bundled BC share a provider name.
Composite JCA key generation failed on the tested device.

Mitigation:

Use lightweight cryptographic primitives without
modifying the global provider registry.

Status: Bypassed on the tested Android device.

This is a compatibility finding, not a proven
cryptographic vulnerability.

### PQC-HI-004: Component key exposure

Observed:

Initial Kotlin implementation exposed component
key properties through internal visibility.

Mitigation:

Sealed interfaces and private implementations.

Status: Hardened at the normal application API level.

Reflection and compromised-process access are
outside this protection boundary.

### PQC-HI-005: Malformed content coverage

Mitigation:

Adversarial testing of exact-length malformed
signatures, random public keys, signature mutations,
invalid Ed25519 encodings and mixed components.

Status: Tested for selected adversarial inputs.

Exhaustive malformed-input safety is not established.

### PQC-HI-006: Private key lifecycle

Status: Open.

Required:

- Reviewed encrypted private key storage
- Key recovery policy
- Device binding
- Key rotation
- Component-aware revocation
- Backup and migration policy
- Memory exposure analysis

### PQC-HI-007: Protocol security policy

Status: Open.

Required:

- Authenticated peer identity binding
- Canonical handshake transcript encoding
- Protocol version and algorithm binding
- Role and session binding
- Downgrade prevention
- Key confirmation
- Replay protection independent of signature bytes
- Forward secrecy and post-compromise security analysis
- Deniability and non-repudiation policy

## 6. Security assumptions

Composite security depends on the security properties
of its component algorithms and the prehash.

Component keys must never be reused as standalone
keys or as components of another composite key.

Signing keys and key establishment keys must
remain separate.

Trust in the complete composite public key must
be established by the application protocol.

Composite ML-DSA does not provide quantum SUF-CMA
security. Applications requiring this property
must not assume that this construction supplies it.

See RFC 10073 Sections 9.2 and 9.3.

## 7. Validation results

| Test suite | Passed | Total |
|---|---:|---:|
| JVM lightweight prototype | 20 | 20 |
| JVM JCA/lightweight interoperability | 20 | 20 |
| Android production security | 25 | 25 |
| Android RFC verification and negative tests | 15 | 15 |
| Android adversarial tests | 12 | 12 |

Total distinct Android HybridIdentity test methods: 52.

The 40-test encapsulation regression repeated existing
security and RFC tests and is not counted again.

Adversarial coverage includes:

- 1000 random exact-length signatures
- 256 random public key inputs
- 256 sampled single-bit signature mutations
- All 256 supported context lengths
- Mixed signature components
- Mixed public key components
- Invalid Ed25519 point encodings
- Noncanonical Ed25519 scalar
- Defensive copying
- Public API isolation

Random public keys may be structurally valid.
Successful decoding does not establish trust.

## 8. Validation limitations

- Tests were executed on one Android 10 ARM64 device.
- JVM interoperability uses the same BC library.
- RFC verification vectors are not exhaustive.
- No independent cryptographic implementation audit.
- No formal security proof for the application protocol.
- No guaranteed JVM private-key zeroization.
- No comprehensive side-channel assessment.
- No coverage-guided fuzzing.
- No FIPS certification claim.
- Full application regression passed: 351/351 tests.
- Regression duration: 70.633 seconds.
- Regression date: 2026-11-27.

## 9. Integration restrictions

HybridIdentity must not be treated as a complete
E2EE implementation.

Production deployment requires a reviewed
authenticated key establishment protocol and
private key lifecycle design.

The current module must not be used to claim
forward secrecy, post-compromise security or
complete quantum-safe messaging.

## 10. References

- RFC 10073
- RFC 9881
- RFC 8032
- NIST FIPS 204
- Bouncy Castle 1.83
