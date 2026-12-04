"""Adversarial tests for database ownership identity."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_ownership_v1 import (
    OwnershipBusy,
    OwnershipInvalid,
)


class DatabaseOwnershipTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name).resolve()
        self.directory = self.root / "private"
        self.directory.mkdir(mode=0o700)

        self.database = self.directory / "messenger.db"
        self.database.touch(mode=0o600)
        self.database.chmod(0o600)

    def owner(self, path=None):
        result = DatabaseOwnership(
            self.database if path is None else path
        )
        self.addCleanup(result.close)
        return result

    def assert_held(self, owner):
        self.assertEqual(owner.state, "HELD")
        owner.require_held()

    def assert_rejected(self, owner, **kwargs):
        with self.assertRaises(
            (OwnershipInvalid, OSError)
        ):
            owner.acquire(**kwargs)

        self.assertEqual(owner.state, "INVALID")

        with self.assertRaises(OwnershipInvalid):
            owner.require_held()

    def assert_invalidated(self, owner):
        with self.assertRaises(
            (OwnershipInvalid, OSError)
        ):
            owner.require_held()

        self.assertEqual(owner.state, "INVALID")

        with self.assertRaises(OwnershipInvalid):
            owner.require_held()

    def test_01_existing_database(self):
        owner = self.owner()
        owner.acquire()
        self.assert_held(owner)

    def test_02_create_database(self):
        self.database.unlink()

        owner = self.owner()
        owner.acquire(create=True)

        self.assert_held(owner)
        self.assertTrue(self.database.is_file())

        self.assertEqual(
            self.database.stat().st_mode & 0o777,
            0o600,
        )

    def test_03_missing_database(self):
        self.database.unlink()

        self.assert_rejected(self.owner())

        self.assertFalse(self.database.exists())

    def test_04_relative_path(self):
        with self.assertRaises(OwnershipInvalid):
            DatabaseOwnership("messenger.db")

    def test_05_noncanonical_path(self):
        path = (
            str(self.directory)
            + "/../private/messenger.db"
        )

        with self.assertRaises(OwnershipInvalid):
            DatabaseOwnership(path)

    def test_06_database_symlink(self):
        alias = self.directory / "alias.db"
        alias.symlink_to(self.database)

        self.assert_rejected(self.owner(alias))

    def test_07_database_hardlink(self):
        alias = self.directory / "alias.db"
        os.link(self.database, alias)

        self.assert_rejected(self.owner())
        self.assert_rejected(self.owner(alias))

    def test_08_database_permissions(self):
        self.database.chmod(0o644)

        self.assert_rejected(self.owner())

    def test_09_directory_permissions(self):
        self.directory.chmod(0o755)

        self.assert_rejected(self.owner())

    def test_10_directory_symlink(self):
        alias = self.root / "alias"
        alias.symlink_to(
            self.directory,
            target_is_directory=True,
        )

        self.assert_rejected(
            self.owner(alias / self.database.name)
        )

    def test_11_database_is_directory(self):
        self.database.unlink()
        self.database.mkdir(mode=0o700)

        self.assert_rejected(self.owner())

    def test_12_database_is_fifo(self):
        self.database.unlink()
        os.mkfifo(self.database, 0o600)

        self.assert_rejected(self.owner())

    def test_13_second_owner_busy(self):
        first = self.owner()
        first.acquire()

        second = self.owner()

        with self.assertRaises(OwnershipBusy):
            second.acquire()

        self.assertEqual(second.state, "INVALID")
        self.assert_held(first)

    def test_14_release_and_reacquire(self):
        first = self.owner()
        first.acquire()

        lock_inode = first.lock_path.stat().st_ino

        first.close()
        self.assertEqual(first.state, "CLOSED")

        second = self.owner()
        second.acquire()

        self.assert_held(second)

        self.assertEqual(
            second.lock_path.stat().st_ino,
            lock_inode,
        )

    def test_15_closed_object_reuse(self):
        owner = self.owner()
        owner.acquire()
        owner.close()
        owner.close()

        with self.assertRaises(OwnershipInvalid):
            owner.acquire()

        with self.assertRaises(OwnershipInvalid):
            owner.require_held()

        self.assertEqual(owner.state, "CLOSED")

    def test_16_database_replacement(self):
        owner = self.owner()
        owner.acquire()

        replacement = self.directory / "replacement"
        replacement.touch(mode=0o600)

        os.replace(replacement, self.database)

        self.assert_invalidated(owner)

    def test_17_database_unlink(self):
        owner = self.owner()
        owner.acquire()

        self.database.unlink()

        self.assert_invalidated(owner)

    def test_18_directory_replacement(self):
        owner = self.owner()
        owner.acquire()

        old = self.root / "old-private"
        self.directory.rename(old)

        self.directory.mkdir(mode=0o700)
        self.database.touch(mode=0o600)

        self.assert_invalidated(owner)

    def test_19_lock_replacement(self):
        owner = self.owner()
        owner.acquire()

        replacement = self.directory / "replacement"
        replacement.touch(mode=0o600)

        os.replace(replacement, owner.lock_path)

        self.assert_invalidated(owner)

    def test_20_database_permission_mutation(self):
        owner = self.owner()
        owner.acquire()

        self.database.chmod(0o644)

        self.assert_invalidated(owner)

    def test_21_directory_permission_mutation(self):
        owner = self.owner()
        owner.acquire()

        self.directory.chmod(0o755)

        self.assert_invalidated(owner)

    def test_22_hardlink_mutation(self):
        owner = self.owner()
        owner.acquire()

        os.link(
            self.database,
            self.directory / "alias.db",
        )

        self.assert_invalidated(owner)

    def test_23_reserved_filename(self):
        for suffix in (
            ".owner.lock",
            "-wal",
            "-shm",
            "-journal",
        ):
            with self.subTest(suffix=suffix):
                with self.assertRaises(OwnershipInvalid):
                    DatabaseOwnership(
                        str(self.database) + suffix
                    )

    def test_24_failed_acquisition_cleanup(self):
        self.database.chmod(0o644)

        failed = self.owner()
        self.assert_rejected(failed)

        self.database.chmod(0o600)

        successor = self.owner()
        successor.acquire()

        self.assert_held(successor)

    def test_25_descriptor_leak(self):
        first = self.owner()
        first.acquire()

        before = len(os.listdir("/proc/self/fd"))

        for _ in range(100):
            contender = DatabaseOwnership(
                self.database
            )

            try:
                with self.assertRaises(OwnershipBusy):
                    contender.acquire()
            finally:
                contender.close()

        after = len(os.listdir("/proc/self/fd"))

        self.assertEqual(after, before)
        self.assert_held(first)

        print(
            "DATABASE OWNERSHIP FD LEAK:",
            after - before,
        )

    def test_26_sqlite_compatibility(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode):
                owner = self.owner()
                owner.acquire()

                try:
                    self.assert_held(owner)

                    connection = sqlite3.connect(
                        str(owner.database_path),
                        isolation_level=None,
                    )

                    try:
                        actual = connection.execute(
                            "PRAGMA journal_mode=" + mode
                        ).fetchone()[0]

                        self.assertEqual(
                            actual.upper(),
                            mode,
                        )

                        connection.execute(
                            "CREATE TABLE IF NOT EXISTS "
                            "ownership_test (value INTEGER)"
                        )

                        connection.execute(
                            "BEGIN IMMEDIATE"
                        )

                        connection.execute(
                            "INSERT INTO ownership_test "
                            "VALUES (47)"
                        )

                        self.assert_held(owner)

                        connection.execute("COMMIT")

                        self.assert_held(owner)

                        self.assertEqual(
                            connection.execute(
                                "PRAGMA integrity_check"
                            ).fetchone(),
                            ("ok",),
                        )

                    finally:
                        connection.close()

                    self.assert_held(owner)

                finally:
                    owner.close()


if __name__ == "__main__":
    unittest.main()
