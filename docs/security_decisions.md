
# PQC Messenger — Security Architecture Decisions

Version: 0.1
Status: Draft

## ADR-001: Android Application

Status: Proposed
Decision: Kotlin + Jetpack Compose

Rationale:
- Native Android development
- Modern UI architecture
- Android security API integration

## ADR-002: Backend

Status: Proposed
Decision: Python FastAPI + WebSocket

Rationale:
- Asynchronous message delivery
- Rapid development
- Clear API structure

Security:
- TLS for client-server transport
- Authentication and authorization
- Rate limiting
- Input validation

## ADR-003: Hybrid Key Establishment

Status: Proposed
Candidates:
- ML-KEM-768
- X25519
- HKDF-SHA-256

Requirements:
- Authenticate peer identities
- Use domain-separated key derivation
- Bind session keys to identities
- Prevent key substitution
- Define key lifecycle

Note:
A complete authenticated protocol is required.
Combining algorithms alone does not provide E2EE.

## ADR-004: Message Encryption

Status: Proposed
Decision: AES-256-GCM

Requirements:
- Unique nonce per encryption key
- Authenticated associated data
- Secure key generation
- Replay protection
- Key separation

## ADR-005: Forward Secrecy

Status: Research Required

Requirements:
- Forward secrecy
- Post-compromise security
- Session state persistence
- Out-of-order message handling
- Secure key rotation

Candidate:
- Reviewed ratcheting protocol with PQ support

## ADR-006: Identity Management

Status: Proposed

Requirements:
- Phone-numberless account creation
- Cryptographic device identities
- Contact key verification
- Identity change warnings
- Secure device revocation

## ADR-007: Android Key Storage

Status: Proposed
Decision: Android Keystore

Requirements:
- Protect supported private keys
- Avoid plaintext key storage
- Evaluate hardware-backed protection
- Define recovery and device migration

Note:
Not every PQC key type is supported by Keystore.
Unsupported keys require a reviewed storage design.

## ADR-008: Local Database

Status: Research Required

Requirements:
- Encrypted database at rest
- Secure database key management
- Data deletion policy
- Protection of sensitive metadata

## ADR-009: Media Encryption

Status: Proposed

Requirements:
- Client-side encryption before upload
- Independent attachment keys
- Authenticated file metadata
- Integrity verification
- Safe file parsing

## ADR-010: WebRTC Calls

Status: Research Required

Requirements:
- Authenticated signaling
- End-to-end media protection
- Secure call key establishment
- TURN-only privacy mode
- Call participant verification

## ADR-011: Multi-Device

Status: Research Required

Requirements:
- Per-device cryptographic identities
- Authenticated device enrollment
- Device revocation
- Secure synchronization
- Key change notifications

## ADR-012: Secure Development

Status: Proposed

Requirements:
- Version control
- Automated tests
- Dependency vulnerability scanning
- Secret scanning
- Signed release artifacts
- Independent security review

## ADR-013: Composite Hybrid Identity Signatures

Status: Implemented primitive; protocol integration pending

Decision:
- MLDSA65-Ed25519-SHA512 composite signatures
- RFC 10073 raw key and signature formats
- Bouncy Castle 1.83 lightweight primitives
- Strict AND verification
- Independent component key generation
- Encapsulated composite key objects
- No global security provider modification

Rationale:
- Post-quantum and classical signature combination
- RFC verification vector interoperability
- Android JCA composite provider compatibility findings
- Explicit input length and context validation

Restrictions:
- No standalone reuse of component keys
- No component fallback or downgrade
- No signing and KEM key reuse
- No assumption of quantum SUF-CMA security
- No private key persistence until storage design review
- No E2EE claim based on this primitive alone

Validation:
- 52 distinct Android HybridIdentity test methods passed
- Full application regression passed: 351/351 tests
- Independent security review pending

Reference:
- docs/hybrid_identity_security.md

## Open Questions

Q-01: Which authenticated PQC messaging protocol?
Q-02: Which Android-compatible crypto library?
Q-03: How will ratchet state be persisted?
Q-04: How will users recover lost accounts?
Q-05: How will key transparency be implemented?
Q-06: How will group key management work?
Q-07: How will media E2EE integrate with WebRTC?
