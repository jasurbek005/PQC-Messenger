"""Behavioral tests for the Linux ownership primitive."""

import os
import select
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from integrated_ownership_v1 import (
    OwnershipBusy,
    OwnershipInvalid,
    ProcessOwnership,
)


MODULE_DIR = Path(__file__).resolve().parent


CHILD = """
import sys
import signal

from integrated_ownership_v1 import (
    ProcessOwnership,
    OwnershipBusy,
)

owner = ProcessOwnership(sys.argv[1])

try:
    owner.acquire()
except OwnershipBusy:
    print("BUSY", flush=True)
    sys.exit(23)

try:
    owner.require_held()
    print("HELD", flush=True)

    if sys.argv[2] == "hold":
        while True:
            signal.pause()
finally:
    owner.close()
"""


class OwnershipTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.root = Path(self.tmp.name)
        self.path = self.root / "ownership.lock"

    def owner(self, path=None):
        obj = ProcessOwnership(
            self.path if path is None else path
        )
        self.addCleanup(obj.close)
        return obj

    def create_file(self, mode=0o600):
        self.path.touch()
        self.path.chmod(mode)

    def child_args(self, mode):
        return [
            sys.executable,
            "-c",
            CHILD,
            str(self.path),
            mode,
        ]

    def test_01_initial_state(self):
        owner = self.owner()

        self.assertEqual(owner.state, "NEW")

        with self.assertRaises(OwnershipInvalid):
            owner.require_held()

    def test_02_acquire(self):
        owner = self.owner()
        owner.acquire()

        self.assertEqual(owner.state, "HELD")

    def test_03_verify_held(self):
        owner = self.owner()
        owner.acquire()

        owner.require_held()

        self.assertEqual(owner.state, "HELD")

    def test_04_duplicate_acquire(self):
        owner = self.owner()
        owner.acquire()

        with self.assertRaises(OwnershipInvalid):
            owner.acquire()

        owner.require_held()

    def test_05_independent_owner(self):
        first = self.owner()
        second = self.owner()

        first.acquire()

        with self.assertRaises(OwnershipBusy):
            second.acquire()

        self.assertEqual(second.state, "INVALID")
        first.require_held()

    def test_06_normal_release(self):
        first = self.owner()
        first.acquire()
        first.close()

        self.assertEqual(first.state, "CLOSED")

        second = self.owner()
        second.acquire()
        second.require_held()

    def test_07_repeated_close(self):
        owner = self.owner()
        owner.acquire()

        owner.close()
        owner.close()

        self.assertEqual(owner.state, "CLOSED")

    def test_08_closed_owner_reuse(self):
        owner = self.owner()
        owner.acquire()
        owner.close()

        with self.assertRaises(OwnershipInvalid):
            owner.acquire()

        with self.assertRaises(OwnershipInvalid):
            owner.require_held()

    def test_09_relative_path(self):
        with self.assertRaises(OwnershipInvalid):
            ProcessOwnership("relative.lock")

    def test_10_symlink(self):
        self.create_file()

        alias = self.root / "alias.lock"
        alias.symlink_to(self.path)

        owner = self.owner(alias)

        with self.assertRaises(
            (OwnershipInvalid, OSError)
        ):
            owner.acquire()

        self.assertEqual(owner.state, "INVALID")

    def test_11_hardlink(self):
        self.create_file()

        alias = self.root / "alias.lock"
        os.link(self.path, alias)

        for path in (self.path, alias):
            with self.subTest(path=path):
                owner = self.owner(path)

                with self.assertRaises(
                    OwnershipInvalid
                ):
                    owner.acquire()

                self.assertEqual(
                    owner.state,
                    "INVALID",
                )

    def test_12_invalid_permissions(self):
        self.create_file(0o644)

        owner = self.owner()

        with self.assertRaises(OwnershipInvalid):
            owner.acquire()

        self.assertEqual(owner.state, "INVALID")

    def test_13_directory_as_lock(self):
        self.path.mkdir()

        owner = self.owner()

        with self.assertRaises(
            (OwnershipInvalid, OSError)
        ):
            owner.acquire()

        self.assertEqual(owner.state, "INVALID")

    def test_14_inode_replacement(self):
        owner = self.owner()
        owner.acquire()

        original = self.path.stat()

        replacement = self.root / "replacement"
        replacement.touch(mode=0o600)
        replacement.chmod(0o600)

        os.replace(replacement, self.path)

        current = self.path.stat()

        self.assertNotEqual(
            (original.st_dev, original.st_ino),
            (current.st_dev, current.st_ino),
        )

        with self.assertRaises(OwnershipInvalid):
            owner.require_held()

        self.assertEqual(owner.state, "INVALID")

        with self.assertRaises(OwnershipInvalid):
            owner.require_held()

        owner.close()

    def test_15_lock_file_preservation(self):
        owner = self.owner()
        owner.acquire()

        before = self.path.stat()

        owner.close()

        after = self.path.stat()

        self.assertEqual(
            (before.st_dev, before.st_ino),
            (after.st_dev, after.st_ino),
        )

    def test_16_cross_process_exclusion(self):
        owner = self.owner()
        owner.acquire()

        result = subprocess.run(
            self.child_args("once"),
            cwd=MODULE_DIR,
            capture_output=True,
            text=True,
            timeout=5,
        )

        self.assertEqual(
            result.returncode,
            23,
            result.stderr,
        )

        self.assertEqual(
            result.stdout.strip(),
            "BUSY",
        )

        owner.require_held()

    def test_17_sigkill_recovery(self):
        child = subprocess.Popen(
            self.child_args("hold"),
            cwd=MODULE_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        try:
            ready, _, _ = select.select(
                [child.stdout], [], [], 5
            )

            self.assertTrue(ready)

            self.assertEqual(
                child.stdout.readline().strip(),
                "HELD",
            )

            contender = self.owner()

            with self.assertRaises(OwnershipBusy):
                contender.acquire()

            before = self.path.stat()

            child.kill()

            self.assertEqual(
                child.wait(timeout=5),
                -signal.SIGKILL,
            )

            successor = self.owner()
            successor.acquire()
            successor.require_held()

            after = self.path.stat()

            self.assertEqual(
                (before.st_dev, before.st_ino),
                (after.st_dev, after.st_ino),
            )

        finally:
            if child.poll() is None:
                child.kill()

            child.communicate(timeout=5)

    def test_18_descriptor_cleanup(self):
        first = self.owner()
        first.acquire()

        def descriptors():
            return len(
                os.listdir("/proc/self/fd")
            )

        baseline = descriptors()

        for _ in range(100):
            contender = ProcessOwnership(self.path)

            with self.assertRaises(OwnershipBusy):
                contender.acquire()

            self.assertEqual(
                contender.state,
                "INVALID",
            )

            contender.close()

        self.assertEqual(
            descriptors(),
            baseline,
        )

        first.require_held()


if __name__ == "__main__":
    unittest.main()
