from pathlib import Path
import queue
import secrets
import socket
import subprocess
import sys
import threading
import unittest

from terminal_pair_v1 import MAX_PACKET, SIZE, address, receive_packet


class TerminalPairTests(unittest.TestCase):
    def setUp(self):
        self.room = secrets.token_hex(8)

    def start(self, side):
        proc = subprocess.Popen(
            [sys.executable, "-B", str(Path(__file__).with_name("terminal_pair_v1.py")),
             side, "--room", self.room], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, encoding="utf-8", bufsize=1)
        lines = queue.Queue()

        def read():
            for line in proc.stdout:
                lines.put(line.strip())
            lines.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()

        def cleanup():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            reader.join(timeout=5)
            proc.stdout.close()
            proc.stdin.close()

        self.addCleanup(cleanup)

        def wait(part):
            seen = []
            for _ in range(20):
                line = lines.get(timeout=10)
                if line is None:
                    break
                seen.append(line)
                if part in line:
                    return line
            self.fail((part, seen))

        return proc, wait

    def test_real_process_pair(self):
        a, wa = self.start("A")
        wa("B kutilmoqda")
        b, wb = self.start("B")
        wa("A tayyor")
        wb("B tayyor")
        a.stdin.write("Salom 🔐\n/packet\n")
        wb("A › Salom 🔐")
        self.assertTrue(wa("HEX").startswith("HEX 5051434d"))
        b.stdin.write("Javob\n//slash\n")
        wa("B › Javob")
        wa("B › /slash")
        a.stdin.write("/replay\n")
        wb("paket rad etildi")
        b.stdin.write("/stats\n")
        wb("Yuborildi 2  |  Qabul qilindi 1")
        a.stdin.write("x"*32000+"\n")
        b.stdin.write("y"*32000+"\n")
        wa("B › yyyyy")
        wb("A › xxxxx")
        a.stdin.write("/quit\n")
        self.assertEqual(a.wait(timeout=10), 0)
        self.assertEqual(b.wait(timeout=10), 0)
        self.assertFalse(Path(address(self.room)).exists())

    def test_no_listener_and_busy_room(self):
        b, wb = self.start("B")
        wb("Avval A")
        self.assertEqual(b.wait(timeout=5), 1)
        a, wa = self.start("A")
        wa("B kutilmoqda")
        other, wait = self.start("A")
        wait("Xona band")
        self.assertEqual(other.wait(timeout=5), 1)
        a.send_signal(2)
        self.assertEqual(a.wait(timeout=5), 0)

    def test_bad_room_and_frame_bounds(self):
        for name in ("", "a/b", "x"*33):
            with self.assertRaises(ValueError):
                address(name)
        a, b = socket.socketpair()
        with a, b:
            for n in (0, MAX_PACKET + 1):
                a.sendall(SIZE.pack(n))
                with self.assertRaises(ValueError):
                    receive_packet(b)
            a.sendall(SIZE.pack(100) + b"short")
            a.shutdown(socket.SHUT_WR)
            with self.assertRaises(EOFError):
                receive_packet(b)
