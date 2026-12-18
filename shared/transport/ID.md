# PQC ID 1.2

This test app uses com.example.pqcmessenger.idchat and a separate private
database. It does not import earlier credentials, contacts or conversations.

Run mobile/android-lan/start-internet.sh. The one-hour trial prints one
PQCN1 server credential. Keep it private. The temporary public reverse
proxy terminates TLS and can see credentials, public identity keys,
network identifiers and traffic metadata. The existing PQCH coordinator
still checks peer identity and encrypts messages on the endpoints.

Open ID yoki QR orqali ulanish. The inviting device enters the server
credential once in the running app and selects Taklif yaratish. This
registers its public key for three minutes. Its 12 hex ID is the first
48 bits of the public key SHA-256. It is a routing hint with possible
collisions. Concurrent duplicate hosts are rejected. Never trust an ID
alone. A second device can scan one static PQCD1 QR or paste the same
private invitation. The invitation includes the server credential and
full host fingerprint. Alternatively, configure the same server on both
devices and enter the waiting device ID.

The directory matches the guest to a waiting key and returns each party
the other public key and a separate single-use ticket. Compare all eight
groups independently before both users approve. This is a symmetric
comparison of the two full key fingerprints. Approval enrolls the exact
key, then opens a fresh handshake. A mismatched request must be rejected.
If one party declines, the other may need to exit the waiting screen.
Tickets expire in four minutes. To reconnect create a new invitation.
The host server is temporary, so changing servers requires updating the
server credential. A changed or reinstalled identity gets a new ID.
Previous manual chat seat codes are available via --rooms N.

Run python3 -B -m unittest discover -s mobile/android-lan/tests -p 'test_*.py'
and :app:testDebugUnitTest. The Android camera, device keystore and external
network still require a two-phone test.
