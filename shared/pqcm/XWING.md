# Phase 03 — signed X-Wing frames

XWingExchange is the Android cryptographic worker for PQCH v1. It calls
the existing Kotlin XWingHybridKem and HybridIdentity with BC 1.83. It
does not replace Android security providers, authenticate contacts by
itself, create durable peer identities, or send packets. Run off the UI
thread. Each call returns a candidate to the coordinator.

| Call | Input and checks | Output |
|---|---|---|
| start | Local signing pair and previously trusted peer key, distinct identities | Fresh nonce and ephemeral public key, signed M1 (8601 bytes) |
| respond | Exact M1, pinned identities, INIT signature, public key decode, required reservation callback | X-Wing encapsulation, signed M2 with MacR (4601 bytes) |
| Offer.accept | M2 header and ID, RESPONSE signature over M1 and M2 prefix, one decapsulation, MacR | M3 (76 bytes) |
| AwaitConfirm.accept | M3, ID and MacI | Staged M4 (76 bytes) and candidate traffic keys |
| AwaitAck.accept | M4, ID and MacA | Initiator candidate traffic keys |

The local coordinator must select the correct role, enforce deadlines,
peer trust and revocation, bind the exact handshake and serialize cancellation
with publication. It must reserve replay state before allowing responder
encapsulation, handle errors after reservation and authorize installation.
Never use the test reservation callback for live traffic. M4 is a candidate;
do not publish before responder installation is authorized and durable.
Do not use the old QR session secret as a fallback.

Byte arrays exposed as frames are copies. Each accept atomically takes its
pending value once, even when input fails. A concurrent close cannot cancel
a worker that already took ownership. Discard late outputs. Close unused
handles and confirmation results. The worker clears owned shared-secret
buffers on consumption or failure. Dropping the BC private-key reference
does not guarantee JVM memory erasure.

## Targeted checks

From android/ with the project's Gradle setup:

    ./gradlew :app:testDebugUnitTest --tests 'com.example.pqcmessenger.crypto.XWingExchangeTest'

JUnit uses fresh composite identities, real X-Wing, a test-only admission
callback and memory counters. No Android device is required. From the repo
root, python3 -B mobile/android-lan/tests/interop.py compares generated
M2, M3 and M4 bytes with the Python synthetic fixtures. That comparison
checks transcript compatibility, not independent post-quantum providers.
No ChatActivity wiring or LAN protocol change is part of this patch.
