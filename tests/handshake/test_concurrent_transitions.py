import threading
import unittest

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass


THREADS = 8
ROUNDS = 100
TIMEOUT = 10


@dataclass(frozen=True)
class Ticket:
    context: str
    generation: int
    operation: int
    revision: int


class Coordinator:

    def __init__(self, context="A"):
        self.lock = threading.Lock()
        self.context = context
        self.state = "PENDING"
        self.generation = 1
        self.operation = 0
        self.revision = 1
        self.worker = None
        self.commit_owner = None
        self.secret = bytearray(b"\xA5" * 32)
        self.owner = "COORDINATOR"
        self.active = False
        self.tombstone = False
        self.installations = 0

    def admit(self):
        with self.lock:
            if (
                self.state != "PENDING"
                or self.worker is not None
                or self.owner != "COORDINATOR"
            ):
                return None

            self.operation += 1

            self.worker = Ticket(
                self.context,
                self.generation,
                self.operation,
                self.revision
            )

            self.owner = "WORKER"
            return self.worker

    def _wipe_locked(self):
        if self.owner != "COORDINATOR":
            return False

        self.secret[:] = b"\x00" * len(self.secret)
        self.owner = "NONE"
        return True

    def wipe(self):
        with self.lock:
            if self.state != "ABORT_PENDING":
                return False

            return self._wipe_locked()

    def cancel(self):
        with self.lock:
            if self.state == "COMMITTING":
                self.state = "RECOVERY_REQUIRED"
                return True

            if self.state not in ("PENDING", "READY"):
                return False

            self.generation += 1

            if self.worker is not None:
                self.state = "CANCEL_PENDING"
            else:
                self._wipe_locked()
                self.state = "ABORT_PENDING"

            return True

    def change_revision(self):
        with self.lock:
            self.revision += 1

    def complete(self, ticket):
        with self.lock:
            if ticket is None or ticket is not self.worker:
                return False

            self.worker = None
            self.owner = "COORDINATOR"

            valid = (
                self.state == "PENDING"
                and ticket.context == self.context
                and ticket.generation == self.generation
                and ticket.operation == self.operation
                and ticket.revision == self.revision
            )

            if valid:
                self.state = "READY"
                return True

            self._wipe_locked()
            self.state = "ABORT_PENDING"
            return False

    def persist_abort(self, durable):
        with self.lock:
            if (
                self.state != "ABORT_PENDING"
                or self.owner != "NONE"
                or self.worker is not None
                or self.commit_owner is not None
                or not durable
            ):
                return False

            self.tombstone = True
            self.state = "ABORTED"
            return True

    def begin_commit(self, authorized, intent_durable):
        with self.lock:
            if (
                self.state != "READY"
                or self.owner != "COORDINATOR"
                or self.worker is not None
                or self.commit_owner is not None
                or not authorized
                or not intent_durable
            ):
                return None

            self.commit_owner = object()
            self.owner = "COMMIT_WORKER"
            self.state = "COMMITTING"

            return self.commit_owner

    def finish_commit(self, token):
        with self.lock:
            if (
                token is None
                or token is not self.commit_owner
                or self.state not in (
                    "COMMITTING",
                    "RECOVERY_REQUIRED"
                )
            ):
                return False

            self.commit_owner = None
            self.owner = "COORDINATOR"
            self._wipe_locked()
            self.state = "RECOVERY_REQUIRED"

            return True

    def reconcile(self, complete, policy):
        with self.lock:
            if (
                self.state != "RECOVERY_REQUIRED"
                or self.commit_owner is not None
                or self.owner != "NONE"
                or not complete
                or not policy
            ):
                return False

            self.active = True
            self.installations = 1
            self.state = "ESTABLISHED"

            return True

    def snapshot(self):
        with self.lock:
            return {
                "state": self.state,
                "owner": self.owner,
                "active": self.active,
                "tombstone": self.tombstone,
                "installations": self.installations,
                "worker": self.worker is not None,
                "commit_worker": self.commit_owner is not None,
                "wiped": not any(self.secret)
            }


def race(executor, actions):
    barrier = threading.Barrier(len(actions))

    def run(action):
        barrier.wait(timeout=TIMEOUT)
        return action()

    futures = [
        executor.submit(run, action)
        for action in actions
    ]

    return [
        future.result(timeout=TIMEOUT)
        for future in futures
    ]


class ConcurrentTransitionTests(unittest.TestCase):

    def test_duplicate_worker_admission(self):
        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()

                results = race(
                    executor,
                    [c.admit] * THREADS
                )

                accepted = [
                    t for t in results
                    if t is not None
                ]

                self.assertEqual(len(accepted), 1)
                self.assertEqual(
                    c.snapshot()["owner"],
                    "WORKER"
                )

                self.assertTrue(c.complete(accepted[0]))
                self.assertFalse(c.snapshot()["active"])

    def test_duplicate_worker_completion(self):
        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()
                ticket = c.admit()

                results = race(
                    executor,
                    [lambda: c.complete(ticket)] * THREADS
                )

                self.assertEqual(sum(results), 1)
                self.assertEqual(
                    c.snapshot()["state"],
                    "READY"
                )
                self.assertFalse(c.snapshot()["active"])

    def test_cancel_while_worker_owns_secret(self):
        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()
                ticket = c.admit()

                running = threading.Event()
                release = threading.Event()

                def worker():
                    running.set()

                    if not release.wait(TIMEOUT):
                        raise TimeoutError("worker release")

                    return c.complete(ticket)

                future = executor.submit(worker)

                try:
                    self.assertTrue(running.wait(TIMEOUT))

                    cancelled = executor.submit(c.cancel)

                    self.assertTrue(
                        cancelled.result(timeout=TIMEOUT)
                    )

                    state = c.snapshot()

                    self.assertEqual(
                        state["state"],
                        "CANCEL_PENDING"
                    )

                    self.assertEqual(state["owner"], "WORKER")
                    self.assertFalse(state["wiped"])
                    self.assertFalse(c.wipe())
                    self.assertFalse(c.persist_abort(True))

                finally:
                    release.set()

                self.assertFalse(
                    future.result(timeout=TIMEOUT)
                )

                self.assertTrue(c.snapshot()["wiped"])
                self.assertFalse(c.persist_abort(False))
                self.assertTrue(c.persist_abort(True))
                self.assertTrue(c.snapshot()["tombstone"])

    def test_cancel_completion_race(self):
        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()
                ticket = c.admit()

                results = race(
                    executor,
                    [
                        c.cancel,
                        lambda: c.complete(ticket)
                    ]
                )

                self.assertTrue(results[0])

                state = c.snapshot()

                self.assertEqual(
                    state["state"],
                    "ABORT_PENDING"
                )

                self.assertTrue(state["wiped"])
                self.assertFalse(state["worker"])
                self.assertFalse(state["active"])
                self.assertTrue(c.persist_abort(True))

    def test_trust_revision_before_completion(self):
        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()
                ticket = c.admit()

                executor.submit(
                    c.change_revision
                ).result(timeout=TIMEOUT)

                result = executor.submit(
                    c.complete,
                    ticket
                ).result(timeout=TIMEOUT)

                self.assertFalse(result)
                self.assertTrue(c.snapshot()["wiped"])
                self.assertFalse(c.snapshot()["active"])
                self.assertTrue(c.persist_abort(True))

    def test_duplicate_commit_entry(self):
        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()
                c.complete(c.admit())

                results = race(
                    executor,
                    [
                        lambda: c.begin_commit(True, True)
                    ] * THREADS
                )

                accepted = [
                    token for token in results
                    if token is not None
                ]

                self.assertEqual(len(accepted), 1)
                self.assertFalse(c.snapshot()["active"])

                self.assertTrue(
                    c.finish_commit(accepted[0])
                )

                self.assertTrue(c.reconcile(True, True))
                self.assertEqual(
                    c.snapshot()["installations"], 1
                )

    def test_cancel_during_commit(self):
        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()
                c.complete(c.admit())

                token = c.begin_commit(True, True)

                self.assertIsNotNone(token)

                results = race(
                    executor,
                    [
                        c.cancel,
                        lambda: c.reconcile(True, True)
                    ]
                )

                self.assertTrue(results[0])
                self.assertFalse(results[1])

                state = c.snapshot()

                self.assertEqual(
                    state["state"],
                    "RECOVERY_REQUIRED"
                )

                self.assertFalse(state["active"])
                self.assertFalse(state["wiped"])
                self.assertTrue(state["commit_worker"])

                self.assertFalse(c.persist_abort(True))
                self.assertFalse(c.finish_commit(object()))
                self.assertTrue(c.finish_commit(token))
                self.assertFalse(c.reconcile(True, False))
                self.assertTrue(c.reconcile(True, True))

    def test_duplicate_recovery(self):
        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for _ in range(ROUNDS):
                c = Coordinator()
                c.complete(c.admit())

                token = c.begin_commit(True, True)
                c.finish_commit(token)

                results = race(
                    executor,
                    [
                        lambda: c.reconcile(True, True)
                    ] * THREADS
                )

                self.assertEqual(sum(results), 1)
                self.assertTrue(c.snapshot()["active"])
                self.assertEqual(
                    c.snapshot()["installations"], 1
                )

    def test_cross_context_isolation(self):
        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for _ in range(ROUNDS):
                a = Coordinator("A")
                b = Coordinator("B")

                ta, tb = race(
                    executor,
                    [a.admit, b.admit]
                )

                results = race(
                    executor,
                    [
                        lambda: a.complete(tb),
                        lambda: b.complete(ta)
                    ]
                )

                self.assertEqual(results, [False, False])

                self.assertTrue(a.snapshot()["worker"])
                self.assertTrue(b.snapshot()["worker"])

                self.assertFalse(a.snapshot()["wiped"])
                self.assertFalse(b.snapshot()["wiped"])

                self.assertTrue(a.complete(ta))
                self.assertTrue(b.complete(tb))


if __name__ == "__main__":
    unittest.main(verbosity=2)
