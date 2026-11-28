# Handshake Domain Separation and Key Labels

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. KDF domain

Exact US-ASCII string:

PQC-Messenger-HS-v1-KDF

Domain length: 23 bytes.

No NUL terminator or newline is included.

## 3. Canonical info encoding

info = DOMAIN || U8(key_id) || U16BE(L) || TH

| Offset | Field | Size |
|---|---|---|
| 0 | Domain | 23 |
| 23 | Key identifier | 1 |
| 24 | Output length | 2 |
| 26 | Transcript hash | 64 |

Total info length: 90 bytes.

L is the output length in bytes.

All registered v1 keys require L = 32.

Transcript hashes require exactly 64 bytes.

## 4. Key registry

| ID | Key | Parent | Transcript |
|---|---|---|---|
| 0x01 | K_confirm_R | PRK | TH2 |
| 0x02 | K_confirm_I | PRK | TH2 |
| 0x03 | K_ack_R | PRK | TH2 |
| 0x04 | K_app_root | PRK | TH2 |
| 0x05 | K_I2R | K_app_root | TH5 |
| 0x06 | K_R2I | K_app_root | TH5 |

IDs 0x00 and 0x07 through 0xFF are unassigned.

Reject all unassigned identifiers.

Do not reuse assigned identifiers for other purposes.

## 5. Derivation operation

K = HKDF-Expand(parent, info, 32)

For a 32-byte output:

K = HMAC-SHA256(parent, info || 0x01)

The final 0x01 is the HKDF block counter,
not the key identifier.

Do not apply HKDF-Extract again during
these Expand-only operations.

## 6. Key separation

Confirmation keys must not be used for encryption.

Application keys must not be used for confirmation.

The completion key is distinct from both
confirmation keys.

Application root is not a traffic key.

Application traffic keys use the final TH5 context.

Ratchet initialization requires separately
specified labels and key derivation.

## 7. API policy

Use a typed internal key identifier registry.

Do not expose arbitrary caller-defined labels.

Do not accept arbitrary transcript stages.

Each registered key has a fixed parent,
transcript stage and output length.

The low-level info encoder cannot independently
authenticate the transcript or its stage.

The higher-level key schedule must enforce
the registered parent and stage policy.

## 8. Validation scope

Reference checks cover canonical encoding,
reserved identifiers, invalid input lengths,
deterministic derivation and synthetic mutations.

Distinct fixture outputs do not establish
cryptographic independence or protocol security.

Production Kotlin implementation is pending.

Independent security review remains required.
