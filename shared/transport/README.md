# Android LAN transport

The default Python relay still serves the Java demo. Run
`python3 mobile/android-lan/pqc_lan.py --pqch` for the Kotlin transport.
Both clients need the same private QR (PQCH1, IPv4, port, certificate digest,
bearer token, pipe separated). Never log the code. Restart the relay after
a pair disconnects. This QR authenticates the relay only. Each device must
separately enroll and verify its peer's identity before opening a link.

Create AndroidHandshake.lan(context, pin, role) on an IO worker. Use one
initiator and one responder. Launch link.run(code, onReady, onMessage) in a
lifecycle-owned coroutine. Callbacks run on IO. Dispatch UI updates to Main.
Cancel on teardown. Use a new coordinator and link on every retry.
trySend accepts a copy into a bounded queue only after local establishment.
It cannot confirm remote delivery. The responder queues M4 before onReady.
The relay forwards one binary frame per message. WAIT and READY are server
controls only. Frame validation and trust decisions remain with the clients.

## Loopback integration

Use JDK 17, Kotlin 1.9, Python with aiohttp and qrcode, and OpenSSL.
Set CP to the colon-separated paths to bcprov-jdk18on 1.83, okhttp 3.14.9,
okio 1.17.2, ZXing core 3.4.1 and kotlinx-coroutines-core-jvm 1.7.3 jars. Run from repo root
in Bash. This test uses temporary device identities and in-memory counters.

```bash
set -eu
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
c=android/app/src/main/java/com/example/pqcmessenger/crypto
t=mobile/android-lan/tests
javac -encoding UTF-8 -cp "$CP" -d "$out/java" \
  shared/pqcm/src/main/java/com/example/pqcmessenger/wire/*.java \
  shared/transport/src/main/java/com/example/pqcmessenger/lan/Relay.java
kotlinc -cp "$CP:$out/java" -d "$out/kt" "$t/LanInterop.kt" \
  "$c"/{HybridIdentity,XWingHybridKem,XWingExchange,PqcmV1,PqcmSession,HandshakeCoordinator,IdentityVault,PeerQr,LanLink}.kt
python3 -B "$t/lan_interop.py" kotlin -cp "$CP:$out/java:$out/kt" \
  com.example.pqcmessenger.crypto.LanInteropKt
```
