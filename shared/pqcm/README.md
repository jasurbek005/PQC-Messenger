# PQCM host-message v1

Both Android builds include src/main/java from this directory. Keep the repository
layout when opening either Gradle project. HostPacket is shared with the LAN
client. The Python reference is tests/handshake/integrated_message_v1.py.

## Session contract

Select the format from the established session. Never retry a rejected frame
with another decoder. The Kotlin SecurePacketCodec also starts with PQCM and
version 1, but uses a different session ID, IV, AAD and layout. Keep its keys
and session IDs separate. LocalEncryption history is unchanged.

The 50-byte big-endian header contains PQCM, version 1, sender 1 or 2,
32 binary SID bytes, an 8-byte counter and a 4-byte plaintext length (1..65536).
The remainder is ciphertext and a 16-byte GCM tag. Nonce is the sender as a
4-byte integer followed by the 8-byte counter. AAD is the ASCII domain
PQC-Messenger/host-message/v1, a zero byte and the entire header.

Use independent 32-byte AES traffic keys per direction and fresh session.
HostPacket expects in-memory SecretKeySpec traffic keys, not a Keystore wrapping key.
Reserve counters durably before sealReserved. Never reuse a counter with the
same key, even across different SIDs or failed sends. Retire at 2^24 messages.
Missing state after a restart must not silently reset a counter under an old key.
For openAndCommit, null means a genuinely new receiving session. Persist the
new counter with an atomic greater-than check bound to the active session.
The callback returns true only after commit. A stale or missing session must fail.
These functions do not provision sessions, implement database recovery, or
connect ChatActivity to the relay.

## Focused checks from repository root

Use the project's Python handshake environment and a JDK. Kotlin mode also
requires kotlinc 1.9.0 on PATH. The synthetic adapter is used only in tests.

    python3 -B mobile/android-lan/tests/interop.py
    python3 -B mobile/android-lan/tests/interop.py --kotlin
    bash mobile/android-lan/tests/run-smoke.sh
