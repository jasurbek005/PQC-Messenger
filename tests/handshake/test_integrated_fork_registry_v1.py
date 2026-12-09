"""Permanent fork registry regression.

Controlled Linux research runtime only.
"""

import os
import tempfile
import unittest

from pathlib import Path

import integrated_fork_isolation_v1 as isolation

from integrated_ownership_v1 import ProcessOwnership

from test_integrated_managed_fork_v1 import fork_child


class ForkRegistryTests(unittest.TestCase):

    def test_01_child_registry_and_mutex_reset(self):

        with tempfile.TemporaryDirectory() as directory:

            root = Path(directory).resolve()
            root.chmod(0o700)

            owner = ProcessOwnership(root / "parent.lock")
            owner.acquire()

            try:
                mutex = isolation._registry_mutex
                weak_before = set(isolation._owners)
                strong_before = set(
                    isolation._retained_owners
                )

                self.assertIn(owner, weak_before)
                self.assertIn(owner, strong_before)
                self.assertTrue(strong_before)

                def child():

                    self.assertIsNot(
                        isolation._registry_mutex,
                        mutex,
                    )

                    self.assertEqual(
                        len(isolation._owners), 0
                    )

                    self.assertEqual(
                        len(isolation._retained_owners), 0
                    )

                    current = isolation._registry_mutex

                    self.assertTrue(
                        current.acquire(blocking=False)
                    )

                    try:
                        self.assertTrue(
                            current.acquire(blocking=False)
                        )
                        current.release()
                    finally:
                        current.release()

                fork_child(child, expected=0)

                self.assertIs(
                    isolation._registry_mutex,
                    mutex,
                )

                self.assertEqual(
                    set(isolation._owners),
                    weak_before,
                )

                self.assertEqual(
                    set(isolation._retained_owners),
                    strong_before,
                )

                owner.require_held()

            finally:
                owner.close()

    def test_02_independent_child_ownership(self):

        with tempfile.TemporaryDirectory() as directory:

            root = Path(directory).resolve()
            root.chmod(0o700)

            parent = ProcessOwnership(root / "parent.lock")
            parent.acquire()

            try:

                def child():

                    owner = ProcessOwnership(
                        root / "independent.lock"
                    )

                    try:
                        owner.acquire()
                        owner.require_held()

                        self.assertEqual(
                            owner.state, "HELD"
                        )

                        self.assertIn(
                            owner, isolation._owners
                        )

                    finally:
                        owner.close()

                    self.assertEqual(
                        owner.state, "CLOSED"
                    )

                    self.assertNotIn(
                        owner, isolation._owners
                    )

                    self.assertNotIn(
                        owner,
                        isolation._retained_owners,
                    )

                fork_child(child, expected=0)

                parent.require_held()

            finally:
                parent.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
