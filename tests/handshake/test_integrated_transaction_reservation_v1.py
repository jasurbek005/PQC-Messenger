import tempfile
import unittest
from pathlib import Path

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection, ManagedConnectionError
from integrated_operation_lifecycle_v1 import LifecycleBusy
from integrated_ownership_v1 import OwnershipInvalid


class TransactionReservationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        authority = object()
        self.owner = DatabaseOwnership(Path(directory.name) / "db", authority=authority)
        self.owner.acquire(create=True, authority=authority)
        self.addCleanup(self.owner.close, authority=authority)
        self.first = ManagedConnection(self.owner, authority=authority)
        self.second = ManagedConnection(self.owner, authority=authority)
        for connection in (self.first, self.second):
            self.addCleanup(connection.close)
            connection.open()

    def test_busy_close_preserves_open_connection(self):
        reservation = self.first._reserve_transaction()
        with self.assertRaises(LifecycleBusy):
            self.first._reserve_transaction()
        with self.assertRaises(LifecycleBusy):
            self.first.close()
        self.first.require_open()
        self.assertEqual(self.owner.active_count, 2)
        self.second.close()
        self.assertEqual(self.owner.active_count, 1)
        self.first._cancel_transaction_reservation(reservation)
        self.first.close()
        self.assertEqual(self.owner.active_count, 0)
        with self.assertRaises(ManagedConnectionError):
            self.first._reserve_transaction()

    def test_reservations_are_connection_specific_and_single_use(self):
        first = self.first._reserve_transaction()
        second = self.second._reserve_transaction()
        with self.assertRaises(OwnershipInvalid):
            self.second._cancel_transaction_reservation(first)
        with self.assertRaises(LifecycleBusy):
            self.second.close()
        self.first._cancel_transaction_reservation(first)
        replacement = self.first._reserve_transaction()
        with self.assertRaises(OwnershipInvalid):
            self.first._cancel_transaction_reservation(first)
        with self.assertRaises(LifecycleBusy):
            self.first.close()
        self.first._cancel_transaction_reservation(replacement)
        self.second._cancel_transaction_reservation(second)
