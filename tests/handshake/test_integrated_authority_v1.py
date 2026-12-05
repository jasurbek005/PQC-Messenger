"""Adversarial tests for managed ownership authority.

Tests the cooperating-caller API boundary.
Not a sandbox against arbitrary Python execution.
"""

import os
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_ownership_v1 import (
    ProcessOwnership,
    OwnershipInvalid,
    OwnershipBusy,
    OwnershipCleanupFailed,
)

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_operation_lifecycle_v1 import (
    OperationKind,
    LifecycleBusy,
)


class AuthorityTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)
        self.root.chmod(0o700)

        self.db = DatabaseOwnership(
            self.root / "test.db"
        )

        self.inner = self.db._owner
        self.addCleanup(self.cleanup_owner)

    def cleanup_owner(self):
        if self.db.state != "CLEANUP_FAILED":
            self.db.close()

    def acquire(self):
        self.db.acquire(create=True)

    def begin(self):
        token = self.db.begin_operation(
            OperationKind.WORKER
        )
        self.addCleanup(
            self.db.finish_operation, token
        )
        return token

    def reject(self, method, *args, **kwargs):
        with self.assertRaisesRegex(
            OwnershipInvalid,
            "authority mismatch",
        ):
            method(*args, **kwargs)

    def test_01_unauthorized_acquire(self):
        self.reject(self.inner.acquire)

        self.assertEqual(self.inner.state, "NEW")
        self.assertEqual(self.db.state, "NEW")

        self.acquire()
        self.db.require_held()

    def test_02_unauthorized_require_held(self):
        self.acquire()
        self.reject(self.inner.require_held)
        self.db.require_held()

    def test_03_unauthorized_begin(self):
        self.acquire()

        self.reject(
            self.inner.begin_operation,
            OperationKind.WORKER,
        )

        self.assertEqual(self.db.active_count, 0)

    def test_04_unauthorized_require_operation(self):
        self.acquire()
        token = self.begin()

        self.reject(
            self.inner.require_operation,
            token,
        )

        self.db.require_operation(token)

    def test_05_unauthorized_finish(self):
        self.acquire()
        token = self.begin()

        self.reject(
            self.inner.finish_operation,
            token,
        )

        self.assertEqual(self.db.active_count, 1)
        self.db.require_operation(token)

    def test_06_unauthorized_close(self):
        self.acquire()
        self.reject(self.inner.close)

        self.assertEqual(self.inner.state, "HELD")
        self.db.require_held()

    def test_07_wrong_authority(self):
        self.acquire()

        class EqualAuthority:
            def __eq__(self, other):
                return True

        for authority in (
            None,
            object(),
            EqualAuthority(),
        ):
            with self.subTest(
                authority=type(authority).__name__
            ):
                self.reject(
                    self.inner.close,
                    authority=authority,
                )

        self.db.require_held()

    def test_08_foreign_database_authority(self):
        self.acquire()

        foreign = DatabaseOwnership(
            self.root / "foreign.db"
        )
        self.addCleanup(foreign.close)
        foreign.acquire(create=True)

        authority = (
            foreign._DatabaseOwnership__owner_authority
        )

        self.reject(
            self.inner.close,
            authority=authority,
        )

        self.db.require_held()
        foreign.require_held()

    def test_09_rejection_preserves_exclusion(self):
        self.acquire()
        self.reject(self.inner.close)

        contender = DatabaseOwnership(
            self.db.database_path
        )
        self.addCleanup(contender.close)

        with self.assertRaises(OwnershipBusy):
            contender.acquire()

        self.db.require_held()

    def test_10_active_token_preservation(self):
        self.acquire()
        token = self.begin()

        self.reject(self.inner.close)
        self.reject(
            self.inner.finish_operation,
            token,
        )

        with self.assertRaises(LifecycleBusy):
            self.db.close()

        self.assertEqual(self.db.state, "HELD")
        self.assertEqual(self.db.active_count, 1)
        self.db.require_operation(token)

    def test_11_authorized_database_lifecycle(self):
        self.acquire()

        for kind in OperationKind:
            token = self.db.begin_operation(kind)

            self.db.require_operation(token)
            self.assertEqual(self.db.active_count, 1)

            self.db.finish_operation(token)
            self.assertEqual(self.db.active_count, 0)

        self.db.close()

        self.assertEqual(self.db.state, "CLOSED")
        self.assertEqual(self.inner.state, "CLOSED")

    def test_12_standalone_compatibility(self):
        owner = ProcessOwnership(
            self.root / "standalone.lock"
        )
        self.addCleanup(owner.close)

        owner.acquire()
        owner.require_held()

        token = owner.begin_operation(
            OperationKind.WORKER
        )

        owner.require_operation(token)
        owner.finish_operation(token)
        owner.close()

        self.assertEqual(owner.state, "CLOSED")

    def test_13_cleanup_failure_propagation(self):
        # Run in a child so uncertain cleanup cannot
        # contaminate the parent test process.
        pid = os.fork()

        if pid == 0:
            try:
                db = DatabaseOwnership(
                    self.root / "cleanup.db"
                )
                db.acquire(create=True)

                fd = db._database_fd
                real_close = os.close

                def uncertain_close(number):
                    if number == fd:
                        raise OSError(
                            "Injected cleanup failure"
                        )
                    return real_close(number)

                with patch(
                    "os.close",
                    side_effect=uncertain_close,
                ):
                    with self.assertRaises(OSError):
                        db.close()

                self.assertEqual(
                    db.state,
                    "CLEANUP_FAILED",
                )
                self.assertEqual(
                    db._owner.state,
                    "HELD",
                )

                with self.assertRaises(
                    OwnershipCleanupFailed
                ):
                    db.close()

                with self.assertRaises(
                    OwnershipInvalid
                ):
                    db.begin_operation(
                        OperationKind.WORKER
                    )

                os._exit(0)

            except BaseException:
                os._exit(1)

        _, status = os.waitpid(pid, 0)
        self.assertTrue(os.WIFEXITED(status))
        self.assertEqual(os.WEXITSTATUS(status), 0)

    def test_14_fork_authority_isolation(self):
        self.acquire()

        authority = (
            self.db._DatabaseOwnership__owner_authority
        )

        pid = os.fork()

        if pid == 0:
            try:
                with self.assertRaisesRegex(
                    OwnershipInvalid,
                    "Process identity mismatch",
                ):
                    self.inner.require_held(
                        authority=authority
                    )

                with self.assertRaises(
                    OwnershipInvalid
                ):
                    self.db.require_held()

                os._exit(0)

            except BaseException:
                os._exit(1)

        _, status = os.waitpid(pid, 0)

        self.assertTrue(os.WIFEXITED(status))
        self.assertEqual(os.WEXITSTATUS(status), 0)

        self.db.require_held()


if __name__ == "__main__":
    unittest.main(verbosity=2)
