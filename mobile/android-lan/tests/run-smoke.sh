#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
cleanup_test(){
  if [[ -n ${pid:-} ]]; then kill -INT "$pid" 2>/dev/null || true; kill "$pid" 2>/dev/null || true; fi
  rm -rf -- "$tmp"
}
trap cleanup_test EXIT
m=https://repo.maven.apache.org/maven2
curl -fsSL "$m/com/squareup/okhttp3/okhttp/3.14.9/okhttp-3.14.9.jar" -o "$tmp/http.jar"
curl -fsSL "$m/com/squareup/okio/okio/1.17.2/okio-1.17.2.jar" -o "$tmp/io.jar"
curl -fsSL "$m/com/google/zxing/core/3.4.1/core-3.4.1.jar" -o "$tmp/zxing.jar"
javac -encoding UTF-8 -cp "$tmp/*" -d "$tmp" tests/RelaySmoke.java app/src/main/java/com/example/pqcmessenger/lan/Channel.java ../../shared/transport/src/main/java/com/example/pqcmessenger/lan/{Relay,InternetRelay}.java ../../shared/pqcm/src/main/java/com/example/pqcmessenger/wire/HostPacket.java
python3 -B -c 'import pqc_lan as p,sys; p.asyncio.run(p.serve(p.Path(sys.argv[1]),"127.0.0.1",18765))' "$tmp" >"$tmp/log" &
pid=$!
for i in {1..50}; do grep -q 'QR rasm' "$tmp/log" && break; sleep 0.1; done
timeout 25s java -cp "$tmp:$tmp/*" com.example.pqcmessenger.lan.RelaySmoke "$tmp/pair.png"
