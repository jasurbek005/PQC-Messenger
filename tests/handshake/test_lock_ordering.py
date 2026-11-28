import threading
import unittest

from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations


TIMEOUT = 10
ROUNDS = 100
THREADS = 8

REGISTRY = 10
CONTEXT = 20
SESSION = 30

local = threading.local()


class LockOrderError(RuntimeError):
    pass


def held_locks():
    if not hasattr(local, "stack"):
        local.stack = []

    return local.stack


def require_unlocked():
    if held_locks():
        raise LockOrderError(
            "External operation under application lock"
        )


class RankedLock:

    def __init__(self, rank):
        self.rank = rank
        self.lock = threading.Lock()

    @contextmanager
    def hold(self):
        stack = held_locks()

        if stack and self.rank <= stack[-1].rank:
            raise LockOrderError(
                "Invalid lock acquisition order"
            )

        if not self.lock.acquire(timeout=TIMEOUT):
            raise TimeoutError("Lock acquisition timeout")

        stack.append(self)

        try:
            yield
        finally:
            try:
                if not stack or stack[-1] is not self:
                    raise LockOrderError(
                        "Invalid lock release order"
                    )

                stack.pop()
            finally:
                self.lock.release()


class LockOrderingTests(unittest.TestCase):

    def test_all_lock_permutations(self):
        for order in permutations(
            (REGISTRY, CONTEXT, SESSION)
        ):
            with self.subTest(order=order):
                locks = [
                    RankedLock(rank)
                    for rank in order
                ]

                def acquire_all():
                    with locks[0].hold():
                        with locks[1].hold():
                            with locks[2].hold():
                                return True

                if order == (
                    REGISTRY, CONTEXT, SESSION
                ):
                    self.assertTrue(acquire_all())
                else:
                    with self.assertRaises(
                        LockOrderError
                    ):
                        acquire_all()

                self.assertEqual(held_locks(), [])

    def test_recursive_acquisition_rejected(self):
        for rank in (REGISTRY, CONTEXT, SESSION):
            lock = RankedLock(rank)

            with lock.hold():
                with self.assertRaises(LockOrderError):
                    with lock.hold():
                        self.fail("Recursive acquisition")

            self.assertEqual(held_locks(), [])

    def test_equal_rank_rejected(self):
        for rank in (REGISTRY, CONTEXT, SESSION):
            a = RankedLock(rank)
            b = RankedLock(rank)

            with a.hold():
                with self.assertRaises(LockOrderError):
                    with b.hold():
                        self.fail("Equal rank acquisition")

            self.assertEqual(held_locks(), [])

    def test_exception_releases_locks(self):
        a = RankedLock(REGISTRY)
        b = RankedLock(CONTEXT)

        for _ in range(ROUNDS):
            with self.assertRaises(ValueError):
                with a.hold():
                    with b.hold():
                        raise ValueError("Injected failure")

            self.assertEqual(held_locks(), [])

            with a.hold():
                with b.hold():
                    self.assertEqual(
                        len(held_locks()), 2
                    )

    def test_external_operation_guard(self):
        operations = (
            "database",
            "network",
            "cryptography",
            "worker_join",
            "provider"
        )

        for rank in (REGISTRY, CONTEXT, SESSION):
            lock = RankedLock(rank)

            for operation in operations:
                with self.subTest(
                    rank=rank,
                    operation=operation
                ):
                    with lock.hold():
                        with self.assertRaises(
                            LockOrderError
                        ):
                            require_unlocked()

                    require_unlocked()

    def test_concurrent_ordered_acquisition(self):
        registry = RankedLock(REGISTRY)
        context = RankedLock(CONTEXT)
        session = RankedLock(SESSION)

        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for _ in range(ROUNDS):
                barrier = threading.Barrier(THREADS)
                counter = [0]

                def worker():
                    barrier.wait(TIMEOUT)

                    with registry.hold():
                        with context.hold():
                            with session.hold():
                                counter[0] += 1

                    return len(held_locks())

                futures = [
                    executor.submit(worker)
                    for _ in range(THREADS)
                ]

                results = [
                    f.result(TIMEOUT)
                    for f in futures
                ]

                self.assertEqual(counter[0], THREADS)
                self.assertEqual(
                    results, [0] * THREADS
                )

    def test_reverse_order_race(self):
        a = RankedLock(REGISTRY)
        b = RankedLock(CONTEXT)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for _ in range(ROUNDS):
                barrier = threading.Barrier(2)

                def ordered():
                    with a.hold():
                        barrier.wait(TIMEOUT)

                        with b.hold():
                            return True

                def reversed_order():
                    with b.hold():
                        barrier.wait(TIMEOUT)

                        try:
                            with a.hold():
                                return False
                        except LockOrderError:
                            return True

                first = executor.submit(ordered)
                second = executor.submit(reversed_order)

                self.assertTrue(first.result(TIMEOUT))
                self.assertTrue(second.result(TIMEOUT))

    def test_independent_context_progress(self):
        a = RankedLock(CONTEXT)
        b = RankedLock(CONTEXT)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for _ in range(ROUNDS):
                entered = threading.Event()
                release = threading.Event()

                def first():
                    with a.hold():
                        entered.set()

                        if not release.wait(TIMEOUT):
                            raise TimeoutError(
                                "Context release"
                            )

                    return True

                def second():
                    with b.hold():
                        return True

                future = executor.submit(first)

                try:
                    self.assertTrue(
                        entered.wait(TIMEOUT)
                    )

                    other = executor.submit(second)

                    self.assertTrue(
                        other.result(TIMEOUT)
                    )

                    self.assertFalse(future.done())

                finally:
                    release.set()

                self.assertTrue(
                    future.result(TIMEOUT)
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
