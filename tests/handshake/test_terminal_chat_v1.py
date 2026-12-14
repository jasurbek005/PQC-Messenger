import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from integrated_message_v1 import MAX_BODY
from terminal_chat_v1 import chat


class TerminalChatTests(unittest.TestCase):
    def run_chat(self, *lines, mode="WAL"):
        output, prompts = [], []
        pending = iter((*lines, "/quit"))

        def read(prompt):
            prompts.append(prompt)
            return next(pending)

        chat(read, output.append, mode)
        return prompts, output

    def test_bidirectional_and_replay(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode):
                prompts, output = self.run_chat("Salom 🔐", "/packet", "/replay",
                                                "Javob", "/stats", mode=mode)
                self.assertIn("B qabul qildi  › Salom 🔐", output)
                self.assertIn("A qabul qildi  › Javob", output)
                self.assertIn("Takroriy paket rad etildi.", output)
                self.assertTrue(any(x.startswith("Paket HEX") for x in output))
                self.assertIn("A → B  1    B → A  1", output)
                self.assertTrue(prompts[3].startswith("B → A"))

    def test_new_session_forgets_last_packet(self):
        _, out = self.run_chat("test", "/new", "/packet", "/replay", "/stats")
        self.assertEqual(out.count("Hali paket yo‘q."), 2)
        self.assertIn("A → B  0    B → A  0", out)

    def test_side_selection_and_input_validation(self):
        _, out = self.run_chat("/b", "//quit", "/b", "x"*(MAX_BODY+1), " ", "/unknown",
                               "a\x1b[31m", "/stats")
        self.assertIn("A qabul qildi  › /quit", out)
        self.assertIn("A → B  0    B → A  2", out)
        self.assertNotIn("\x1b", "".join(out))
        self.assertTrue(any("juda uzun" in line for line in out))

    def test_eof_cleans_temporary_databases(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).with_name("terminal_chat_v1.py"))],
                input="Salom\n", capture_output=True, text=True, timeout=20,
                env=dict(os.environ, TMPDIR=tmp),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Demo yakunlandi.", proc.stdout)
            self.assertEqual(os.listdir(tmp), [])
