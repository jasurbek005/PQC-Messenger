# Handshake HKDF Specification

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Decision: ADR-HS-001
- Status: Research draft
- Reference: RFC 5869
- Production approval: Not granted

## 2. Primitive

HKDF-SHA256.
HashLen = 32 bytes.
Maximum output = 8160 bytes.

## 3. Extract

PRK = HMAC-SHA256(salt, IKM)

The HMAC key is salt.
The HMAC message is IKM.

## 4. Expand

T(0) = empty
T(i) = HMAC-SHA256(PRK, T(i-1) || info || U8(i))

OKM is the first L bytes of the concatenated blocks.

The block counter starts at one.
The maximum block counter is 255.

The project API accepts output lengths 1..8160.
The project API requires a 32-byte PRK.

These API restrictions are project policy.

## 5. Handshake extraction

SS is the 32-byte X-Wing shared secret.
TH2 is the 64-byte signed response transcript hash.

SaltDomain is the exact US-ASCII string:

PQC-Messenger-HS-v1-ExtractSalt

SaltDomain length: 31 bytes.

No terminating NUL or newline is included.

salt = SHA256(SaltDomain || TH2)

PRK = HKDF-Extract(salt, SS)

Salt length: 32 bytes.
PRK length: 32 bytes.

The salt is public.

This is a project-specific construction,
not a standardized handshake key schedule.

## 6. API compatibility

Existing HkdfSha256.deriveKey performs
Extract and Expand together.

Add separate internal Extract and Expand
operations during implementation.

Preserve existing deriveKey behavior.

Do not substitute combined deriveKey
for Expand-only operations.

Do not use PRK directly as a traffic key.

## 7. Security requirements

- Validate shared secret length.
- Validate transcript length.
- Use authenticated canonical transcript bytes.
- Use distinct labels for each derived key.
- Do not log production secret values.
- Clear temporary secret arrays on failure.
- Prevent application activation before confirmation.
- Preserve existing RFC test compatibility.

## 8. Open findings

KS-001: Separate Extract and Expand API.
KS-002: Dedicated confirmation MAC module.
KS-003: Authenticated activation gate.
KS-004: Caller-owned shared secret lifecycle.
KS-005: JVM/provider secret copies.
KS-006: Partial output cleanup on failure.

## 9. Validation scope

Reference Python implementation uses RFC 5869
SHA-256 test cases A.1, A.2 and A.3.

Synthetic fixtures are public test data.

Reference checks do not validate the existing
Kotlin implementation or integrated handshake.

Independent protocol review remains pending.
