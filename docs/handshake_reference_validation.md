# Consolidated Handshake Reference Validation

## Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Research reference
- Production approval: Not granted

## Reference artifacts

- tests/handshake/reference_v1.py
- tests/handshake/test_reference_v1.py
- tests/handshake/vectors_v1.json
- tests/handshake/SHA256SUMS

## Scope

The reference implements deterministic
synthetic handshake fixture construction.

It includes canonical message framing,
SHA-512 transcript stages, HKDF-SHA256,
confirmation HMACs, application key
derivation and session identifier generation.

All secret values in the fixture are public
test data and must never be used in production.

## Validation

Run from tests/handshake:

python3 -B -m unittest -v test_reference_v1

Verify artifact integrity:

sha256sum -c SHA256SUMS

Regenerate fixtures:

python3 -B reference_v1.py

## Compatibility

The consolidated fixture must reproduce
the previously recorded confirmation tags,
TH5, application root, directional keys
and session identifier.

Future Kotlin tests must reproduce these
values byte for byte.

## Limitations

The reference is not a handshake engine.

It does not implement actual X-Wing KEM,
identity signature generation or verification,
identity trust, replay persistence,
transactional activation or secret erasure.

The parser validates framing only.

Low-level derivation functions do not enforce
authenticated state or transcript ownership.

Fixture agreement is not independent
cryptographic verification.

No production Kotlin code is modified.

Independent protocol analysis remains required.
