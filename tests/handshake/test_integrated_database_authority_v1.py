"""Managed database authority adversarial tests.

Linux host research only.
Cooperating-caller API boundary, not a Python sandbox.
"""

import os
import tempfile
import traceback
import unittest

from pathlib import Path

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_ownership_v1 import (
    OwnershipBusy,
    OwnershipInvalid,
)

from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
    OperationKind,
)


class DatabaseAuthorityTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name).resolve()
        self.root.chmod(0o700)

        self.authority = object()

        self.db = DatabaseOwnership(
            self.root / "managed.db",
            authority=self.authority,
        )

        self.addCleanup(
            self.db.close,
            authority=self.authority,
        )

    def acquire(self):
        self.db.acquire(
            create=True,
            authority=self.authority,
        )

    def begin(self, kind=OperationKind.CONNECTION):
        token = self.db.begin_operation(
            kind,
            authority=self.authority,
        )

        self.addCleanup(
            self.db.finish_operation,
            token,
            authority=self.authority,
        )

        return token

    def reject(self, method, *args, **kwargs):
        with self.assertRaisesRegex(
            OwnershipInvalid,
            "Database owner authority mismatch",
        ):
            method(*args, **kwargs)

    def assert_held(self):
        self.db.require_held(
            authority=self.authority,
        )
        self.assertEqual(self.db.state, "HELD")

    def test_01_unauthorized_acquire(self):
        self.reject(self.db.acquire, create=True)

        self.assertEqual(self.db.state, "NEW")
        self.assertFalse(self.db.database_path.exists())

        self.acquire()
        self.assert_held()

    def test_02_unauthorized_require_held(self):
        self.acquire()

        self.reject(self.db.require_held)
        self.assert_held()

    def test_03_unauthorized_begin(self):
        self.acquire()

        self.reject(
            self.db.begin_operation,
            OperationKind.CONNECTION,
        )

        self.assertEqual(self.db.active_count, 0)

    def test_04_unauthorized_require_operation(self):
        self.acquire()
        token = self.begin()

        self.reject(
            self.db.require_operation,
            token,
        )

        self.db.require_operation(
            token,
            authority=self.authority,
        )

    def test_05_unauthorized_finish(self):
        self.acquire()
        token = self.begin()

        self.reject(
            self.db.finish_operation,
            token,
        )

        self.assertEqual(self.db.active_count, 1)

    def test_06_unauthorized_close(self):
        self.acquire()

        self.reject(self.db.close)
        self.assert_held()

    def test_07_wrong_authority(self):
        self.acquire()

        for authority in (None, object()):
            with self.subTest(authority=authority):
                self.reject(
                    self.db.close,
                    authority=authority,
                )

        self.assert_held()

    def test_08_equality_spoofing(self):
        self.acquire()

        class EqualAuthority:
            def __eq__(self, other):
                return True

        self.reject(
            self.db.close,
            authority=EqualAuthority(),
        )

        self.assert_held()

    def test_09_foreign_runtime_authority(self):
        self.acquire()

        foreign_authority = object()

        foreign = DatabaseOwnership(
            self.root / "foreign.db",
            authority=foreign_authority,
        )

        self.addCleanup(
            foreign.close,
            authority=foreign_authority,
        )

        foreign.acquire(
            create=True,
            authority=foreign_authority,
        )

        self.reject(
            self.db.close,
            authority=foreign_authority,
        )

        self.reject(
            foreign.close,
            authority=self.authority,
        )

        self.assert_held()

        foreign.require_held(
            authority=foreign_authority,
        )

    def test_10_exclusion_preservation(self):
        self.acquire()
        self.reject(self.db.close)

        contender = DatabaseOwnership(
            self.db.database_path,
        )

        self.addCleanup(contender.close)

        with self.assertRaises(OwnershipBusy):
            contender.acquire()

        self.assert_held()

    def test_11_active_token_preservation(self):
        self.acquire()
        token = self.begin()

        self.reject(self.db.close)
        self.reject(self.db.finish_operation, token)

        self.assertEqual(self.db.active_count, 1)

        self.db.require_operation(
            token,
            authority=self.authority,
        )

    def test_12_authorized_lifecycle(self):
        self.acquire()

        for kind in OperationKind:
            with self.subTest(kind=kind):
                token = self.db.begin_operation(
                    kind,
                    authority=self.authority,
                )

                self.db.require_operation(
                    token,
                    authority=self.authority,
                )

                self.assertEqual(
                    self.db.active_count, 1
                )

                self.db.finish_operation(
                    token,
                    authority=self.authority,
                )

                self.assertEqual(
                    self.db.active_count, 0
                )

        self.db.close(
            authority=self.authority,
        )

        self.assertEqual(self.db.state, "CLOSED")

    def test_13_active_resource_close_rejection(self):
        self.acquire()
        self.begin()

        with self.assertRaises(LifecycleBusy):
            self.db.close(
                authority=self.authority,
            )

        self.assert_held()
        self.assertEqual(self.db.active_count, 1)

    def test_14_fork_authority_rejection(self):
        self.acquire()

        pid = os.fork()

        if pid == 0:
            try:
                with self.assertRaisesRegex(
                    OwnershipInvalid,
                    "Process identity mismatch",
                ):
                    self.db.require_held(
                        authority=self.authority,
                    )

                with self.assertRaises(
                    OwnershipInvalid,
                ):
                    self.db.close(
                        authority=self.authority,
                    )

                os._exit(0)

            except BaseException:
                traceback.print_exc()
                os._exit(1)

        _, status = os.waitpid(pid, 0)

        self.assertTrue(os.WIFEXITED(status))
        self.assertEqual(os.WEXITSTATUS(status), 0)

        self.assert_held()

    def test_15_invalidated_ownership_cleanup(self):
        self.acquire()
        token = self.begin()

        self.db.database_path.chmod(0o644)

        with self.assertRaises(OwnershipInvalid):
            self.db.require_held(
                authority=self.authority,
            )

        self.assertEqual(self.db.state, "INVALID")

        self.reject(
            self.db.finish_operation,
            token,
        )

        self.assertEqual(self.db.active_count, 1)

        with self.assertRaises(OwnershipInvalid):
            self.db.begin_operation(
                OperationKind.CONNECTION,
                authority=self.authority,
            )

        with self.assertRaises(LifecycleBusy):
            self.db.close(
                authority=self.authority,
            )

        # Registered cleanup retires the token
        # before closing ownership.

    def test_16_standalone_compatibility(self):
        standalone = DatabaseOwnership(
            self.root / "standalone.db",
        )

        self.addCleanup(standalone.close)

        standalone.acquire(create=True)
        standalone.require_held()

        token = standalone.begin_operation(
            OperationKind.CONNECTION,
        )

        standalone.require_operation(token)
        standalone.finish_operation(token)
        standalone.close()

        self.assertEqual(standalone.state, "CLOSED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
