# PQC Messenger

### A Post-Quantum-Oriented Secure Messaging Research Project

**Android • Hybrid Cryptography • Secure Sessions • Encrypted Media**

[GitHub Repository](https://github.com/jasurbek005/PQC-Messenger)

---

## Overview

PQC Messenger is an Android-first secure messaging research and
development project exploring authenticated hybrid post-quantum
cryptography, protected device identities, secure session lifecycle
management, and encrypted media exchange.

The project combines post-quantum and classical cryptographic
components with an Android application, relay infrastructure,
and supporting protocol implementations.

Its primary objective is to investigate how post-quantum
cryptographic mechanisms can be integrated into a practical
mobile messaging architecture.

> **Security notice:** This project is under active development.
> It has not been presented as an independently audited,
> production-ready secure messaging product. Do not use it
> for sensitive communications or rely on it as your only
> protection for confidential information.

## Project Objectives

- Explore hybrid post-quantum key establishment.
- Implement authenticated peer identity and trust verification.
- Develop controlled handshake and session state transitions.
- Protect session lifecycle and replay-sensitive operations.
- Support encrypted message and media exchange.
- Investigate persistent session recovery and crash handling.
- Build and test Android and server-side components.

## Key Technologies

| Area | Technologies |
|---|---|
| Mobile application | Android, Kotlin |
| Build system | Gradle, Android Gradle Plugin |
| Cryptographic provider | Bouncy Castle 1.83 |
| Post-quantum cryptography | X-Wing, ML-KEM-768 |
| Classical cryptography | X25519, Ed25519 |
| Hybrid identity signatures | ML-DSA-65 + Ed25519 |
| Key derivation | HKDF-SHA-256 |
| Authenticated encryption | AES-256-GCM |
| Local persistence | Android Room, SQLite |
| Networking | OkHttp |
| QR processing | ZXing |
| Backend relay | Supabase Edge Functions |
| Backend database | PostgreSQL |
| Additional tooling | Python, TypeScript, SQL |

## Cryptographic Architecture

### 1. Hybrid Key Establishment

The Android cryptographic implementation includes:

- X-Wing hybrid KEM.
- ML-KEM-768 implementation and security tests.
- X25519 key agreement.
- HKDF-SHA-256 key derivation.

X-Wing is used as a hybrid post-quantum key encapsulation
mechanism combining post-quantum and classical cryptographic
components.

The implementation includes handshake processing and
validation across multiple protocol messages.

### 2. Composite Identity

The project includes hybrid identity functionality based on:

- ML-DSA-65.
- Ed25519.

Identity-related components support peer public-key verification,
pinned contact identities, trust state management, revocation,
and re-trust workflows.

Peer identity verification is designed around independent
fingerprint comparison rather than blindly trusting keys
provided by a relay server.

### 3. Handshake and Session Management

The Android implementation contains components for:

- Handshake coordination.
- Initiator and responder state transitions.
- Session key management.
- Confirmation messages.
- Replay protection.
- Cancellation and concurrency handling.
- Persistent session journaling.
- Process restart recovery.

The documented handshake uses M1, M2, M3, and M4 stages.

Session recovery follows a conservative retirement model:
a process restart requires a fresh authenticated handshake
rather than automatically restoring an old active session.

### 4. Message and Media Protection

The project contains secure messaging and media components,
including:

- Secure message processing.
- Session encryption.
- Media encryption envelopes.
- HKDF-based media key derivation.
- AES-GCM authenticated encryption.
- Encrypted media upload and download.
- Media manifests and integrity-related validation.
- Large media transfer planning and progress tracking.
- Transfer recovery and resumable transfer mechanisms.

The current development checkpoint includes V2 HTTPS media
transfer and grant-related functionality.

## Application Architecture

The repository contains several cooperating components.

| Directory | Responsibility |
|---|---|
| `android/` | Main Android application |
| `mobile/android-lan/` | LAN and interoperability implementation |
| `server/` | Server and relay deployment components |
| `shared/` | Shared protocol and cryptographic documentation |
| `supabase/` | Supabase configuration, migrations, functions and media backend |
| `tests/` | Protocol, handshake and integration tests |
| `tools/` | Media and backend validation utilities |
| `docs/` | Architecture, threat models and security specifications |

### Android Application

The Android application is organized into several major areas:

- `crypto/` — identities, KEM, signatures, handshake and sessions.
- `data/` — Room database, entities, repositories and migrations.
- `media/` — encrypted media storage and transfer.
- `ui/` — chat presentation and media interface.

### Backend and Relay

The repository includes a Supabase-based relay implementation
using Edge Functions and PostgreSQL.

Backend responsibilities include relay operations,
invitation and pairing workflows, and supporting media
transfer infrastructure.

The relay architecture is not intended to receive client
private identity keys or plaintext message contents.

However, server-side routing and connection metadata may
still be observable.

See [Supabase documentation](supabase/README-UZ.md).

## Security Engineering

Security-related development areas include:

- Peer identity pinning and fingerprint verification.
- Signature and handshake validation.
- Replay-state reservation.
- Session ownership and lifecycle controls.
- Cancellation and concurrency handling.
- Protected local identity storage.
- Persistent session state validation.
- Adversarial cryptographic input tests.
- Media transfer limits and validation.

Relevant design documents:

- [Security Architecture](docs/architecture.md)
- [Threat Model](docs/threat_model.md)
- [Security Decisions](docs/security_decisions.md)
- [Hybrid Identity Security](docs/hybrid_identity_security.md)
- [KEM Security Audit](docs/kem_security_audit.md)
- [X-Wing Protocol Notes](shared/pqcm/XWING.md)
- [Identity and Trust Model](shared/pqcm/IDENTITY.md)
- [Handshake Coordinator](shared/pqcm/COORDINATOR.md)
- [Session Recovery](shared/pqcm/RECOVERY.md)

## Development Environment

The Android project uses:

- JDK 17
- Android SDK
- Gradle Wrapper
- Kotlin 1.9.0
- Android Gradle Plugin 8.1.0

The current Android configuration specifies:

| Setting | Value |
|---|---|
| Compile SDK | 34 |
| Minimum SDK | 24 |
| Target SDK | 34 |
| Version name | 1.3.1 |
| Version code | 5 |

These are the current project configuration values,
not a statement that every Android version or device
has been independently validated.

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/jasurbek005/PQC-Messenger.git
cd PQC-Messenger
```

### 2. Check Java

```bash
java -version
```

Use JDK 17 for the documented Android build environment.

### 3. Build the Android application

```bash
cd android
chmod +x gradlew
./gradlew :app:assembleDebug
```

### 4. Run unit tests

```bash
./gradlew :app:testDebugUnitTest
```

### 5. Install on a connected Android device

```bash
adb devices
./gradlew :app:installDebug
```

The debug APK is normally generated at:

```text
android/app/build/outputs/apk/debug/app-debug.apk
```

Build availability depends on the local Android SDK,
JDK, dependency repositories, and project configuration.

## Testing

The repository includes multiple test categories:

- Cryptographic unit tests.
- X-Wing exchange tests.
- ML-KEM-768 validation tests.
- Hybrid identity adversarial tests.
- X25519 adversarial tests.
- Handshake lifecycle and state-machine tests.
- Session recovery tests.
- Media encryption and transfer tests.
- LAN interoperability tests.
- Backend and SQL validation tests.

Run the Android unit test suite from the `android/` directory:

```bash
./gradlew :app:testDebugUnitTest
```

Run the LAN interoperability checks from the repository root:

```bash
python3 -B mobile/android-lan/tests/interop.py
```

Run the recovery SQL test:

```bash
python3 -B mobile/android-lan/tests/recovery_sql.py -v
```

Test results depend on the selected test suite and environment.
No fixed test count or independent security certification
is claimed in this document.

## Current Development Status

The repository is actively evolving.

The current development branch is:

```text
feature/pqc-messenger-v2-ui
```

The recorded checkpoint is:

```text
32fc45e
14-C9-E2 local checkpoint:
large media transfer and resume with V2 HTTPS and grants
```

Development areas include:

- Android messaging and media integration.
- Hybrid identity and authenticated handshake.
- Persistent session lifecycle and recovery.
- Large encrypted media transfer.
- Relay and backend integration.
- Security and interoperability testing.

A feature being present in source code or having an
individual test does not necessarily mean that the entire
end-to-end workflow is production-ready.

## Roadmap

Planned research and engineering directions include:

- Further review of the authenticated messaging protocol.
- Independent cryptographic and application security audits.
- Improved forward secrecy and post-compromise security.
- Stronger metadata protection.
- Secure group messaging.
- Multi-device identity and synchronization.
- Encrypted backups and recovery.
- Secure audio and video communication.
- Key transparency mechanisms.
- Reproducible release and deployment processes.

Roadmap items are goals, not claims of completed functionality.

## Security Limitations

PQC Messenger is an experimental project.

Important limitations include:

1. A compromised endpoint may expose plaintext messages
   and cryptographic material.
2. Relay infrastructure may observe routing and connection
   metadata.
3. Android application memory and runtime behavior impose
   limits on secret erasure guarantees.
4. Device loss, storage rollback, backup restoration,
   and identity recovery require careful handling.
5. Post-quantum algorithms alone do not guarantee
   an authenticated end-to-end secure protocol.
6. Production deployment requires further integration,
   independent review, and operational testing.

The current Supabase pilot documentation explicitly warns
against using the pilot for confidential communications.
See [Supabase pilot notes](supabase/README-UZ.md).

## Contributing

Contributions, technical reviews, reproducible test cases,
and security research feedback are welcome.

Before proposing changes:

1. Review the relevant architecture documents.
2. Understand the existing protocol and trust boundaries.
3. Add tests for security-sensitive behavior.
4. Avoid committing secrets, private keys, credentials,
   invitation codes, or production configuration.
5. Document protocol and compatibility changes.

Please report suspected vulnerabilities privately rather
than publishing exploitable details in public issues.

## License

No repository-level license has been confirmed in the
current project structure. Until a license is added,
do not assume that the source code is available for
unrestricted reuse, redistribution, or modification.

---

<div align="center">

**PQC Messenger — Researching the next generation of secure messaging.**

</div>
