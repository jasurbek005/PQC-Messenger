
# PQC Messenger — Technical Requirements

Version: 0.1
Status: Draft

## 1. Project Goal

PQC Messenger is an Android secure messaging application
designed to provide end-to-end encrypted communication
using authenticated hybrid post-quantum key establishment.

The application will support messaging, multimedia,
voice/video calls, groups and multiple devices.

## 2. Functional Requirements

FR-01: Send and receive text messages.
FR-02: Send and receive images and videos.
FR-03: Record and send voice messages.
FR-04: Make audio and video calls.
FR-05: Transfer encrypted files.
FR-06: Create accounts without phone numbers.
FR-07: Support disappearing messages.
FR-08: Support application lock.
FR-09: Verify contact identity keys.
FR-10: Store local messages in an encrypted database.
FR-11: Protect device credentials and cryptographic keys.
FR-12: Queue encrypted messages while recipients are offline.
FR-13: Support encrypted group messaging.
FR-14: Create and restore encrypted backups.
FR-15: Provide spam and abuse protection.
FR-16: Hide sensitive content in notifications.
FR-17: Support multiple devices per account.

## 3. Security Requirements

SR-01: Message contents must be end-to-end encrypted.
SR-02: The server must not possess message decryption keys.
SR-03: Key establishment must authenticate peer identities.
SR-04: Evaluate ML-KEM-768 and X25519 hybrid key exchange.
SR-05: Use authenticated encryption for message contents.
SR-06: Prevent replay of previously accepted messages.
SR-07: Support contact identity key verification.
SR-08: Protect local private keys using Android security APIs.
SR-09: Minimize metadata collected by the server.
SR-10: Define forward secrecy and recovery requirements.
SR-11: Encrypt media attachments before uploading.
SR-12: Authenticate and encrypt media calls end-to-end.
SR-13: Protect account and device linking operations.
SR-14: Validate all untrusted inputs.
SR-15: Do not log passwords, private keys or plaintext messages.

## 4. Initial MVP Scope

The first prototype will include:

- Android application skeleton
- Cryptographic identity generation
- Verified one-to-one encrypted messaging
- Backend message relay
- Offline encrypted message delivery
- Basic encrypted local storage

## 5. Out of Scope for Initial MVP

- Group messaging
- Audio/video calls
- Multi-device synchronization
- Encrypted backups
- Advanced metadata privacy

These features are planned for later releases.

## 6. Security Limitations

No software can guarantee absolute security or anonymity.

A compromised endpoint may expose plaintext messages.
A relay server may observe some routing metadata.
Disappearing messages cannot prevent screenshots or copies.

All security claims require implementation and testing.
