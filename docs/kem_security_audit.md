# KEM Security Audit

## 1. Audit metadata

- Project: PQC Messenger
- Date: 2026-11-27
- Development day: 20
- Audit version: 1.0
- Cryptographic library: Bouncy Castle 1.83
- Runtime: Physical Android 10 device
- Status: Scoped internal audit completed
- Independent security audit: Not performed

## 2. Scope

This audit evaluates the existing implementations of:

- ML-KEM-768
- X25519 key agreement
- X-Wing hybrid KEM

The audit combines source inspection, dependency
bytecode inspection, adversarial instrumentation
tests, and full regression testing.

No production cryptographic code was modified.

## 3. Reference documents

- NIST FIPS 203
- NIST SP 800-227
- RFC 7748
- draft-connolly-cfrg-xwing-kem-11

The X-Wing specification used for this audit
is an Internet-Draft, not a final RFC.

## 4. Validation results

| ID | Security control | Result |
|---|---|---|
| KV-01 | Public key length validation | PASS |
| KV-02 | ML-KEM modulus validation | PASS |
| KV-03 | Noncanonical coefficient rejection | PASS |
| KV-04 | X-Wing ML-KEM component validation | PASS |
| KV-05 | X25519 low-order agreement rejection | PASS |
| KV-06 | Ciphertext length validation | PASS |
| KV-07 | Implicit rejection behavior | PASS |
| KV-08 | Tested exception propagation | PASS |

PASS indicates success within the tested scope.
It does not establish universal security.

## 5. ML-KEM modulus validation

ML-KEM uses modulus q = 3329.

Canonical coefficients are in the range 0 to 3328.

The audit tested:

- Boundary coefficients 0 and 3328.
- Invalid coefficients 3329, 3330 and 4095.
- All 768 coefficient positions.
- Input and output defensive copying.
- Rejection of noncanonical public keys.

Validation is provided by the inspected
Bouncy Castle implementation.

Runtime result: 8/8 tests passed.

## 6. X-Wing modulus validation

X-Wing combines ML-KEM-768 and X25519.

Encoded sizes:

- Public key: 1216 bytes.
- Ciphertext: 1120 bytes.
- Shared secret: 32 bytes.

The embedded ML-KEM public key is validated
through the Bouncy Castle ML-KEM constructor.

The tests preserve the X25519 component while
mutating ML-KEM coefficients.

Runtime result: 8/8 tests passed.

## 7. Implicit rejection

The following behaviors were tested:

- Valid encapsulation and decapsulation.
- Modified ciphertext produces a different secret.
- Deterministic rejection for repeated inputs.
- All-zero ML-KEM ciphertext.
- All-FF ML-KEM ciphertext.
- X-Wing ML-KEM component mutation.

The tests performed 2176 single-bit mutations
across ciphertext byte positions.

The X25519 component remained unchanged
during X-Wing implicit rejection tests.

Runtime result: 10/10 tests passed.

Implicit rejection does not authenticate peers.
A successful decapsulation return value does not
prove that a ciphertext is authentic.

## 8. X25519 adversarial validation

The audit tested:

- Seven low-order input encodings.
- High-bit aliases of low-order inputs.
- Valid X25519 high-bit masking.
- X-Wing low-order public key rejection.
- X-Wing low-order ciphertext rejection.
- Agreement failure exception propagation.
- Successful operations after rejection.

X-Wing public key decoding alone does not
guarantee a valid X25519 agreement.

Low-order rejection occurs during agreement.

Runtime result: 10/10 tests passed.

## 9. Open security finding

### PQC-KV-001: Temporary secret lifecycle

Status: OPEN

Dependency bytecode inspection identified
temporary secret lifecycle concerns inside
the Bouncy Castle X-Wing implementation.

Observations:

- The inner ML-KEM encapsulation result is
  not explicitly destroyed by the inspected
  X-Wing generator.
- The temporary ML-KEM decapsulation secret
  is not explicitly cleared by the inspected
  X-Wing extractor.
- X25519 temporary secret clearing is not
  protected by a finally block in the
  inspected extractor path.

These observations do not establish a
demonstrated memory disclosure or CVE.

Required follow-up:

- Review upstream implementation changes.
- Evaluate dependency update options.
- Review exception-path secret cleanup.
- Avoid unsupported custom cryptographic patches.
- Document residual risk before production release.

## 10. Handshake security requirements

The future authenticated handshake must:

1. Authenticate both peer identities.
2. Bind KEM public keys to authenticated identities.
3. Bind ciphertexts to the handshake transcript.
4. Bind protocol version and algorithm identifiers.
5. Prevent algorithm downgrade.
6. Provide explicit key confirmation.
7. Prevent replay and unknown key-share attacks.
8. Derive independent directional session keys.
9. Reject invalid state transitions.
10. Avoid exposing sensitive failure details.
11. Avoid plaintext or unauthenticated fallback.
12. Define ephemeral key lifecycle and deletion.

These requirements are not yet implemented
as an integrated handshake protocol.

## 11. Test evidence

| Test suite | Passed |
|---|---:|
| Previous regression | 351 |
| ML-KEM modulus | 8 |
| X-Wing modulus | 8 |
| Implicit rejection | 10 |
| X25519 adversarial | 10 |
| Full regression | 387 |

Full regression duration: 72.516 seconds.

Full regression result SHA-256:

08e987abe1f46cdcbaaf4a99b405f77dbb6340d5c61c51685e6e29edcfd78f8a

## 12. Limitations

- Testing was performed on one physical device.
- Constant-time behavior was not established.
- Guaranteed JVM secret zeroization was not established.
- No formal cryptographic proof was performed.
- No independent security audit was performed.
- No FIPS certification is claimed.
- Full protocol authentication remains pending.
- Network interoperability remains pending.
- Forward secrecy and post-compromise security
  are not established at the protocol level.

## 13. Conclusion

All 387 instrumentation tests passed.

The audited KEM validation behavior meets
the tested requirements.

The KEM primitives are candidates for integration
into the authenticated handshake design.

Production security approval is not granted.
