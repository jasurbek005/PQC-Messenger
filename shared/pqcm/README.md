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

## Phase 02 — one installation per device and session ID

The shared Confirmation checks the synthetic or real transcript MAC chain.
Its byte-array getters return copies. Close it in a finally block after use.
The caller must separately authorize the exact SID and local role after
validating KEM, identities, signatures, peer trust and handshake state.
There is no live UI or network caller in this phase.

On a worker thread outside any other transaction, install with PqcmSession
and AndroidPqcmStore. Use one live handle, serialize operations and close
after use. I2R and R2I are mapped directly, without legacy key derivation.
Room v4 reserves both rows once in a transaction. The separate protected
file is written and verified afterwards. This is not an atomic multi-store
commit. A failed install can leave rows or a file. Do not reset, delete or
reuse that SID on retry. Start a fresh authenticated handshake instead.

Only a successful install returns a handle. No restoration from disk by SID.
A failed or uncertain counter commit invalidates the handle. A send burns
its reservation before sealing. Receive commits before releasing plaintext.
Close wipes in-memory traffic key arrays; it does not erase stored records.
Rollback of the entire device state, cleanup of abandoned records, recovery,
revocation and binding the history write to the receive transaction are
separate work. No database migration is included.

The desktop Kotlin interoperability test uses a memory store and synthetic
handshake. PqcmStoreTest is a separate Android instrumentation test for
Room and the Keystore, using temporary IDs and an in-memory database.
