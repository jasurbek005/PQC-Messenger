"""Controlled single-thread fork isolation tests."""

import errno
import gc
import os
import select
import signal
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
import weakref

from pathlib import Path

import integrated_fork_isolation_v1 as isolation

from integrated_ownership_v1 import (
    OwnershipBusy,
    OwnershipInvalid,
    ProcessOwnership,
)

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)


class ForkIsolationTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name).resolve()
        self.root.chmod(0o700)

        self.database = self.root / "messenger.db"
        self.database.touch(mode=0o600)
        self.database.chmod(0o600)

        self.lock = self.root / "process.lock"

    def process_owner(self):
        owner = ProcessOwnership(self.lock)
        self.addCleanup(owner.close)
        owner.acquire()
        return owner

    def database_owner(self):
        owner = DatabaseOwnership(self.database)
        self.addCleanup(owner.close)
        owner.acquire()
        return owner

    def assert_fd_closed(self, fd):
        with self.assertRaises(OSError) as caught:
            os.fstat(fd)

        self.assertEqual(
            caught.exception.errno,
            errno.EBADF,
        )

    def wait_child(self, pid, timeout=5):
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            result, status = os.waitpid(
                pid,
                os.WNOHANG,
            )

            if result == pid:
                return os.waitstatus_to_exitcode(
                    status
                )

            time.sleep(0.01)

        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)

        self.fail("Child process timeout")

    def run_child(self, action, expected=0):
        pid = os.fork()

        if pid == 0:
            try:
                action()
            except BaseException:
                traceback.print_exc()
                os._exit(1)

            os._exit(0)

        self.assertEqual(
            self.wait_child(pid),
            expected,
        )

    def test_01_process_descriptor_closed(self):
        owner = self.process_owner()
        fd = owner._fd

        def child():
            self.assertEqual(
                owner.state,
                "INVALID",
            )
            self.assertIsNone(owner._fd)
            self.assert_fd_closed(fd)

        self.run_child(child)
        owner.require_held()

    def test_02_database_descriptors_closed(self):
        owner = self.database_owner()

        dbfd = owner._database_fd
        lockfd = owner._owner._fd

        def child():
            self.assertEqual(
                owner.state,
                "INVALID",
            )

            self.assertEqual(
                owner._owner.state,
                "INVALID",
            )

            self.assertIsNone(
                owner._database_fd
            )

            self.assertIsNone(
                owner._owner._fd
            )

            self.assert_fd_closed(dbfd)
            self.assert_fd_closed(lockfd)

        self.run_child(child)
        owner.require_held()

    def test_03_inherited_authorization_rejected(self):
        owner = self.database_owner()

        def child():
            for inherited in (
                owner,
                owner._owner,
            ):
                with self.assertRaises(
                    OwnershipInvalid
                ):
                    inherited.require_held()

                with self.assertRaises(
                    OwnershipInvalid
                ):
                    inherited.acquire()

                with self.assertRaises(
                    OwnershipInvalid
                ):
                    inherited.close()

        self.run_child(child)
        owner.require_held()

    def test_04_parent_ownership_preserved(self):
        owner = self.database_owner()

        dbfd = owner._database_fd
        lockfd = owner._owner._fd

        db_before = os.fstat(dbfd)
        lock_before = os.fstat(lockfd)

        self.run_child(lambda: None)

        owner.require_held()

        self.assertEqual(
            owner.state,
            "HELD",
        )

        self.assertEqual(
            os.fstat(dbfd).st_ino,
            db_before.st_ino,
        )

        self.assertEqual(
            os.fstat(lockfd).st_ino,
            lock_before.st_ino,
        )

        contender = DatabaseOwnership(
            self.database
        )

        try:
            with self.assertRaises(
                OwnershipBusy
            ):
                contender.acquire()
        finally:
            contender.close()

    def test_05_child_contender_busy(self):
        owner = self.database_owner()

        def child():
            contender = DatabaseOwnership(
                self.database
            )

            try:
                with self.assertRaises(
                    OwnershipBusy
                ):
                    contender.acquire()
            finally:
                contender.close()

        self.run_child(child)
        owner.require_held()

    def test_06_parent_release_child_alive(self):
        owner = self.database_owner()

        ready_r, ready_w = os.pipe()
        stop_r, stop_w = os.pipe()

        pid = os.fork()

        if pid == 0:
            try:
                os.close(ready_r)
                os.close(stop_w)

                self.assertEqual(
                    owner.state,
                    "INVALID",
                )

                os.write(ready_w, b"R")
                os.close(ready_w)

                self.assertEqual(
                    os.read(stop_r, 1),
                    b"S",
                )

                os.close(stop_r)

            except BaseException:
                traceback.print_exc()
                os._exit(1)

            os._exit(0)

        os.close(ready_w)
        os.close(stop_r)

        reaped = False

        try:
            readable, _, _ = select.select(
                [ready_r], [], [], 5
            )

            self.assertTrue(readable)

            self.assertEqual(
                os.read(ready_r, 1),
                b"R",
            )

            owner.require_held()
            owner.close()

            successor = DatabaseOwnership(
                self.database
            )

            try:
                successor.acquire()
                successor.require_held()
            finally:
                successor.close()

            self.assertEqual(
                os.waitpid(pid, os.WNOHANG),
                (0, 0),
            )

            os.write(stop_w, b"S")

            status = self.wait_child(pid)
            reaped = True

            self.assertEqual(status, 0)

        finally:
            os.close(ready_r)
            os.close(stop_w)

            if not reaped:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

                try:
                    os.waitpid(pid, 0)
                except ChildProcessError:
                    pass

    def test_07_descriptor_number_reuse(self):
        owner = self.process_owner()
        oldfd = owner._fd

        def child():
            self.assert_fd_closed(oldfd)

            fd = os.open(
                "/dev/null",
                os.O_RDONLY,
            )

            try:
                if fd != oldfd:
                    os.dup2(fd, oldfd)

                with self.assertRaises(
                    OwnershipInvalid
                ):
                    owner.close()

                os.fstat(oldfd)

            finally:
                if fd != oldfd:
                    os.close(oldfd)

                os.close(fd)

        self.run_child(child)
        owner.require_held()

    def test_08_cleanup_failure_is_fatal(self):
        class BrokenOwner:
            def _isolate_after_fork(self):
                raise RuntimeError(
                    "Synthetic cleanup failure"
                )

        broken = BrokenOwner()

        isolation.register_owner(broken)

        try:
            self.run_child(
                lambda: os._exit(99),
                expected=125,
            )
        finally:
            isolation.unregister_owner(broken)

    def assert_exec_not_inherited(self, fds):
        expected = []

        for fd in fds:
            info = os.fstat(fd)

            self.assertFalse(
                os.get_inheritable(fd)
            )

            expected.append(
                (fd, info.st_dev, info.st_ino)
            )

        code = """
import ast
import os
import sys

for fd, dev, ino in ast.literal_eval(sys.argv[1]):
    try:
        info = os.fstat(fd)
    except OSError:
        continue

    if (info.st_dev, info.st_ino) == (dev, ino):
        sys.exit(17)

sys.exit(0)
"""

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                code,
                repr(expected),
            ],
            close_fds=False,
            capture_output=True,
            timeout=5,
        )

        self.assertEqual(
            result.returncode,
            0,
            result.stderr,
        )

    def test_09_process_exec_inheritance(self):
        owner = self.process_owner()

        self.assert_exec_not_inherited(
            [owner._fd]
        )

        owner.require_held()

    def test_10_database_exec_inheritance(self):
        owner = self.database_owner()

        self.assert_exec_not_inherited(
            [
                owner._database_fd,
                owner._owner._fd,
            ]
        )

        owner.require_held()

    def test_11_closed_registry_cleanup(self):
        owner = self.database_owner()
        inner = owner._owner

        self.assertIn(
            owner,
            isolation._owners,
        )

        self.assertIn(
            inner,
            isolation._owners,
        )

        owner.close()

        self.assertNotIn(
            owner,
            isolation._owners,
        )

        self.assertNotIn(
            inner,
            isolation._owners,
        )

    def test_12_weak_reference_cleanup(self):
        before = len(isolation._owners)

        owner = ProcessOwnership(self.lock)
        reference = weakref.ref(owner)

        self.assertIn(
            owner,
            isolation._owners,
        )

        del owner
        gc.collect()

        self.assertIsNone(reference())

        self.assertEqual(
            len(isolation._owners),
            before,
        )

    def test_13_multiple_inherited_owners(self):
        first = self.process_owner()
        second = self.database_owner()

        descriptors = (
            first._fd,
            second._database_fd,
            second._owner._fd,
        )

        def child():
            self.assertEqual(
                first.state,
                "INVALID",
            )

            self.assertEqual(
                second.state,
                "INVALID",
            )

            self.assertEqual(
                second._owner.state,
                "INVALID",
            )

            for fd in descriptors:
                self.assert_fd_closed(fd)

            self.assertEqual(
                len(isolation._owners),
                0,
            )

        self.run_child(child)

        first.require_held()
        second.require_held()

    def test_14_child_new_owner_after_release(self):
        owner = self.database_owner()
        owner.close()

        def child():
            successor = DatabaseOwnership(
                self.database
            )

            try:
                successor.acquire()
                successor.require_held()

                self.assertEqual(
                    successor.state,
                    "HELD",
                )

                self.assertIn(
                    successor,
                    isolation._owners,
                )
            finally:
                successor.close()

        self.run_child(child)

        self.assertEqual(
            owner.state,
            "CLOSED",
        )


if __name__ == "__main__":
    unittest.main()
