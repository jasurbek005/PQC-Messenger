
# PQC Messenger — Security Architecture

Version: 0.1
Status: Draft

## 1. Architecture Overview

PQC Messenger is an Android-first secure messaging system.

Main components:

1. Android Client
2. Cryptographic Core
3. Backend Relay Server
4. Key Directory
5. Encrypted Media Storage
6. WebRTC Signaling and TURN Services

## 2. Android Client

Technology: Kotlin and Jetpack Compose.

Responsibilities:

- User interface
- Account and device management
- Message composition and display
- Local encrypted storage
- Key verification
- Network communication
- Media capture and playback

## 3. Cryptographic Core

Responsibilities:

- Identity key management
- Authenticated session establishment
- Hybrid post-quantum key agreement
- Message encryption and decryption
- Session key rotation
- Replay protection
- Cryptographic error handling

Candidate algorithms:

- ML-KEM-768
- X25519
- HKDF-SHA-256
- AES-256-GCM

A complete authenticated protocol and ratchet
must be selected and reviewed before production use.

## 4. Backend Relay Server

Candidate technology: Python FastAPI.

Responsibilities:

- Device registration
- Public key distribution
- Encrypted message routing
- Offline ciphertext queue
- Connection management
- Rate limiting

The backend must not receive private identity keys,
session secrets or plaintext messages.

## 5. Key Directory

The key directory distributes public identity keys
and prekey material.

Security requirements:

- Authenticate key registration
- Prevent unauthorized key replacement
- Notify users of identity key changes
- Support out-of-band key verification

Key transparency is a planned security enhancement.

## 6. Media Storage

Media must be encrypted on the sender device
before upload.

The server stores encrypted files only.

Decryption keys are delivered through authenticated
end-to-end encrypted messages.

## 7. Audio and Video Calls

Candidate technology: WebRTC.

Requirements:

- Secure call signaling
- Authenticated participant identities
- End-to-end media encryption
- Protection against unauthorized call joining
- Privacy controls for IP exposure

Default WebRTC transport encryption alone
does not establish the intended PQC E2EE guarantees.

## 8. Trust Boundaries

TB-01: Android Client <-> Backend Server
TB-02: Backend Server <-> Key Directory
TB-03: Android Client <-> Media Storage
TB-04: Android Client <-> WebRTC/TURN
TB-05: Application <-> Android Operating System

All data crossing trust boundaries
must be authenticated and validated.

## 9. Security Assumptions

- Android devices may be lost or stolen.
- The network may be controlled by an attacker.
- The backend may be compromised.
- Public keys supplied by the server may be malicious.
- A fully compromised endpoint cannot be assumed secure.

## 10. Future Architecture Extensions

- Encrypted group messaging
- Secure multi-device synchronization
- Encrypted backups and recovery
- Metadata protection mechanisms
- Key transparency
- Independent security audits
