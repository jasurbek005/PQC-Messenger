# PQCM 1.1 internet trial
For version 1.2 use [ID.md](ID.md). The instructions below describe version 1.1.

Run mobile/android-lan/start-internet.sh on Linux x86-64 with Python,
aiohttp, qrcode and curl. It uses an installed cloudflared or downloads a
checksum-pinned copy from the official release. Only the loopback listener
is exposed through the temporary public tunnel. Keep it running. For three
independent pairs pass --rooms 3. Each room has two distinct seat codes.
Each code is reusable for its own seat until the process stops or the hour
ends. Stopping the server revokes all codes. Never publish codes or logs.

For an existing HTTPS endpoint, run python3 -B mobile/android-lan/pqc_net.py
--host relay.example.org --port 8768 behind a reverse proxy on the same
machine. Replace the example DNS name. Route /pqch via WebSocket to
127.0.0.1:8768, preserve Authorization, use a trusted public TLS certificate
and disable sensitive logging. The same one-hour trial limit applies.

On both phones use Kontakt qo‘shish. Scan the peer's QR sequence locally
or exchange the complete PQCI1 public cards privately. Verify all 16
fingerprint groups on an independent call to an already known number before
trusting. The card is a stable public identifier. Do not publish it.

Choose Shifrlangan suhbat, the trusted peer, then Internet orqali ulanish.
Paste your own PQCN1 code and check the displayed server against the operator's
address. The second phone uses the other seat. Both must be online within
120 seconds. On interruption, reconnect both phones using their original codes.
Only foreground messages are supported. The relay has no offline mailbox.

The public tunnel terminates TLS and sees the seat credentials, IP addresses,
packet sizes, timing and handshake frames. A seat grants relay access only.
The Android coordinators still verify independently trusted peer keys and
encrypt chat content before transport. Use non-sensitive test messages.
This is a development relay, without account registration, delivery receipts,
abuse management or availability guarantees. LAN mode keeps its pinned relay.

Run python3 -B mobile/android-lan/tests/test_net.py and the Android JVM tests.
The instrumentation APK now uses com.example.pqcmessenger.nettest to avoid
a conflict with older .test installations.
