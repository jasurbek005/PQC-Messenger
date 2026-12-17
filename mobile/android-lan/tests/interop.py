"""Local synthetic test only. No keys are read from a user database."""
from pathlib import Path
from unittest.mock import patch
import os
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[3]
src = Path(__file__).resolve().parents[1] / "app/src/main/java/com/example/pqcmessenger/lan"
sys.path.insert(0, str(root / "tests/handshake"))
import integrated_m2_v1 as m2
import integrated_m4_v1 as m4
from integrated_message_v1 import MessageRejected, HEADER
from test_integrated_message_v1 import channel


def main():
    with tempfile.TemporaryDirectory() as classes:
        compiler = (["java", "-jar", os.environ["ECJ_JAR"], "-8", "-proc:none"]
                    if "ECJ_JAR" in os.environ else ["javac"])
        subprocess.run(compiler + ["-encoding", "UTF-8", "-d", classes, str(src / "Confirmation.java"),
                       str(root / "shared/pqcm/src/main/java/com/example/pqcmessenger/wire/HostPacket.java"), str(Path(__file__).with_name("Interop.java"))], check=True)
        target = "com.example.pqcmessenger.lan.Interop"
        classpath = classes
        language = "Java"
        if "--kotlin" in sys.argv:
            language = "Kotlin"
            kt = root / "android/app/src/main/java/com/example/pqcmessenger/crypto"
            files = ["PqcmV1", "SecurePacketCodec", "SecureMessageProcessor",
                     "SessionEncryption", "HkdfSha256", "ReplayProtector"]
            jar = str(Path(classes) / "interop.jar")
            subprocess.run(["kotlinc", "-classpath", classes, "-jvm-target", "1.8",
                            *(str(kt / (name + ".kt")) for name in files),
                            str(Path(__file__).with_name("KotlinInterop.kt")),
                            "-include-runtime", "-d", jar], check=True)
            classpath = os.pathsep.join([classes, jar])
            target = "com.example.pqcmessenger.lan.KotlinInteropKt"
        for mode in ("WAL", "DELETE"):
            with patch.object(m2, "confirmation_keys", wraps=m2.confirmation_keys) as extract, \
                    patch.object(m4, "application_keys", wraps=m4.application_keys) as derive, \
                    channel(mode) as (left, handle, _, _, _, db, _):
                body = "Salom, Java 🔐".encode()
                reply = "Salom, Python!".encode()
                maximum = bytes(range(256)) * 256
                frame = left.encrypt_message(handle, body)
                values = (extract.call_args.args[0], *derive.call_args.args[:4],
                          frame, body, reply, maximum)
                wire = b"".join(struct.pack(">I", len(v)) + v for v in values)
                result = subprocess.run(["java", "-cp", classpath, target],
                                        input=wire, stdout=subprocess.PIPE, check=True, timeout=25).stdout
                first = HEADER.size + 16 + len(reply)
                for packet, expected in ((result[:first], reply), (result[first:], maximum)):
                    if left.decrypt_message(handle, packet) != expected:
                        raise AssertionError("Different plaintext")
                try:
                    left.decrypt_message(handle, result[:first])
                except MessageRejected:
                    pass
                else:
                    raise AssertionError("Replay")
                if db.execute("SELECT last_counter FROM incoming").fetchone() != (2,):
                    raise AssertionError("Wrong stored counter")
                print(mode, f"M1-M4 confirmation + Python ↔ {language} PQCM + tamper/replay + 64KiB PASS")


if __name__ == "__main__":
    main()
