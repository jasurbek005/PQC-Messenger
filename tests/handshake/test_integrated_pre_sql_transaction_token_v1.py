"""Verify managed token binding before a transaction touches SQLite."""
import multiprocessing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection
from integrated_operation_lifecycle_v1 import LifecycleBusy, OperationKind
from integrated_ownership_v1 import OwnershipInvalid


def opened_pair(directory):
    authority = object()
    owner = DatabaseOwnership(Path(directory) / "db", authority=authority)
    owner.acquire(create=True, authority=authority)
    connections = [ManagedConnection(owner, authority=authority) for _ in range(2)]
    for connection in connections:
        connection.open()
    return owner, authority, *connections


def uncertain(directory, issuing, after):
    check = unittest.TestCase()
    owner, authority, parent, healthy = opened_pair(directory)
    reservation = parent._reserve_transaction()
    other = healthy._reserve_transaction()
    if after:
        healthy._issue_transaction_token(other)
    if not issuing:
        parent._issue_transaction_token(reservation)
    method = "begin_operation" if issuing else "finish_operation"
    original = getattr(owner._owner, method)
    error = RuntimeError("injected token failure")
    captured = []

    def fail(*args, **kwargs):
        if after:
            result = original(*args, **kwargs)
            if issuing:
                captured.append(result)
        raise error

    count = owner.active_count
    with patch.object(owner._owner, method, side_effect=fail):
        operation = parent._issue_transaction_token if issuing else parent._retire_pre_sql_transaction
        with check.assertRaises(RuntimeError) as caught:
            operation(reservation)
        check.assertIs(caught.exception, error)
    check.assertEqual(owner.state, "CLEANUP_FAILED")
    check.assertEqual(owner.active_count, count + (1 if issuing else -1) * int(after))
    with check.assertRaises(LifecycleBusy):
        parent.close()
    with check.assertRaises(OwnershipInvalid):
        parent._cancel_transaction_reservation(reservation)
    with check.assertRaises(OwnershipInvalid):
        parent._retire_pre_sql_transaction(reservation)
    for lost in captured:
        with check.assertRaises(OwnershipInvalid):
            owner.finish_operation(lost, authority=authority)
    if after:
        healthy._retire_pre_sql_transaction(other)
    else:
        healthy._cancel_transaction_reservation(other)
    healthy.close()


class PreSqlTokenTests(unittest.TestCase):
    def test_bound_token_and_generic_compatibility(self):
        with tempfile.TemporaryDirectory() as directory:
            owner, authority, parent, other = opened_pair(directory)
            reservation = parent._reserve_transaction()
            generic = owner.begin_operation(OperationKind.TRANSACTION, authority=authority)
            captured = []
            original = owner._owner.begin_operation

            def issue(*args, **kwargs):
                token = original(*args, **kwargs)
                captured.append(token)
                with self.assertRaises(LifecycleBusy):
                    owner.finish_operation(token, authority=authority)
                return token

            with patch.object(owner._owner, "begin_operation", side_effect=issue):
                parent._issue_transaction_token(reservation)
            self.assertEqual(owner.active_count, 4)
            for operation in (owner.require_operation, owner.finish_operation):
                with self.assertRaises(OwnershipInvalid):
                    operation(captured[0], authority=authority)
            owner.require_operation(generic, authority=authority)
            owner.finish_operation(generic, authority=authority)
            with self.assertRaises(OwnershipInvalid):
                other._retire_pre_sql_transaction(reservation)
            with self.assertRaises(OwnershipInvalid):
                parent._issue_transaction_token(reservation)
            with self.assertRaises(LifecycleBusy):
                parent._cancel_transaction_reservation(reservation)
            parent._retire_pre_sql_transaction(reservation)
            self.assertEqual(owner.active_count, 2)
            parent.close()
            other.close()
            owner.close(authority=authority)

    def test_uncertain_issue_and_retirement(self):
        ctx = multiprocessing.get_context("spawn")
        for issuing in (True, False):
            for after in (False, True):
                with self.subTest(issuing=issuing, after=after), tempfile.TemporaryDirectory() as directory:
                    child = ctx.Process(target=uncertain, args=(directory, issuing, after))
                    child.start()
                    child.join(10)
                    if child.is_alive():
                        child.kill()
                        child.join()
                        self.fail("Token failure scenario timed out")
                    self.assertEqual(child.exitcode, 0)
                    child.close()
