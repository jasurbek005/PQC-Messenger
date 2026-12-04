"""Integrated installation process-crash regression.

Host SQLite research only.
SIGKILL is not a physical power-loss simulation.
"""

import os
import json
import signal
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path

from integrated_v1 import (
    ContextIdentity,
    Role,
)

from integrated_activation_v1 import InstallationBinding
from integrated_recovery_v1 import RecoveryStore


CHECKPOINTS = (
    "VALIDATED",
    "SESSION",
    "KEYS",
    "OUTGOING",
    "INCOMING",
    "COMPLETION",
    "REPLAY",
    "INTENT",
    "AFTER_COMMIT",
)

TABLES = (
    "session",
    "wrapped_keys",
    "outgoing",
    "incoming",
    "completion",
)

WRAPPED = b"W" * 94
NOW = 100
DEADLINE = 60000


def responder_fixture():
    from integrated_m1_v1 import build_m1
    from integrated_m2_v1 import build_m2
    from integrated_m3_v1 import build_m3
    from integrated_m4_v1 import build_m4
    from integrated_crypto_v1 import checked_frame
    from test_integrated_responder_v1 import SyntheticAdapter

    adapter = SyntheticAdapter()

    initiator = b"B" * 1984
    responder = b"A" * 1984
    hid = b"H" * 32
    secret = bytes(range(32))

    ic = ContextIdentity(
        Role.INITIATOR,
        initiator,
        responder,
        hid,
    )

    rc = ContextIdentity(
        Role.RESPONDER,
        responder,
        initiator,
        hid,
    )

    first = build_m1(
        adapter,
        ic,
        initiator,
    )

    try:
        second = build_m2(
            adapter,
            rc,
            responder,
            first.frame,
            b"C" * 1120,
            secret,
        )

        status, third = build_m3(
            adapter,
            ic,
            first.frame,
            second.frame,
            secret,
        )

        if status != "M3_BUILT":
            raise RuntimeError(status)

        status, fourth = build_m4(
            rc,
            second,
            third.frame,
        )

        if status != "M4_BUILT":
            raise RuntimeError(status)

        checked_frame(third.frame, 3, hid)
        checked_frame(fourth.frame, 4, hid)

        return rc, fourth.keys.th5, third.frame, fourth.frame

    finally:
        adapter.destroy_ephemeral(
            first.ephemeral_handle
        )


def make_fixture(role):
    if role is Role.RESPONDER:
        context, th5, m3, m4 = responder_fixture()
    else:
        context = ContextIdentity(
            role,
            b"A" * 1984,
            b"B" * 1984,
            b"H" * 32,
        )
        th5 = b"T" * 64
        m3 = m4 = None

    return {
        "role": role.name,
        "local": context.local_identity.hex(),
        "peer": context.peer_identity.hex(),
        "hid": context.handshake_id.hex(),
        "th5": th5.hex(),
        "m3": None if m3 is None else m3.hex(),
        "m4": None if m4 is None else m4.hex(),
    }


def make_binding(fixture):
    context = ContextIdentity(
        Role[fixture["role"]],
        bytes.fromhex(fixture["local"]),
        bytes.fromhex(fixture["peer"]),
        bytes.fromhex(fixture["hid"]),
    )

    return InstallationBinding(
        context,
        b"I" * 32,
        bytes.fromhex(fixture["th5"]),
        1,
        1,
    )


def frame_arguments(binding, fixture):
    from integrated_crypto_v1 import checked_frame

    if make_binding(fixture) != binding:
        raise RuntimeError("Fixture binding mismatch")

    if binding.context.role is Role.INITIATOR:
        if fixture["m3"] is not None or fixture["m4"] is not None:
            raise RuntimeError("Unexpected initiator frames")
        return {}

    m3 = bytes.fromhex(fixture["m3"])
    m4 = bytes.fromhex(fixture["m4"])

    checked_frame(m3, 3, binding.context.handshake_id)
    checked_frame(m4, 4, binding.context.handshake_id)

    return {"m3": m3, "m4": m4}


def install(store, binding, fixture, checkpoint=None):
    return store.install(
        binding,
        1,
        WRAPPED,
        NOW,
        DEADLINE,
        checkpoint=checkpoint,
        **frame_arguments(binding, fixture),
    )


def child(path, mode, role_name, target, fixture_path):
    role = Role[role_name]
    fixture = json.loads(Path(fixture_path).read_text())
    binding = make_binding(fixture)

    if binding.context.role is not role:
        raise RuntimeError("Child role mismatch")
    store = RecoveryStore(path, mode)

    def checkpoint(name):
        if name == target:
            print(
                f"CRASH_REACHED:{name}",
                flush=True,
            )
            os.kill(os.getpid(), signal.SIGKILL)

    result = install(
        store,
        binding,
        fixture,
        checkpoint,
    )

    raise RuntimeError(
        f"Crash checkpoint not reached: {result}"
    )


class InstallationCrashRegression(unittest.TestCase):

    def snapshot(self, store):
        db = store.connect()

        try:
            return {
                table: db.execute(
                    f"SELECT * FROM {table}"
                ).fetchall()
                for table in TABLES
            }
        finally:
            db.close()

    def check_crash(self, mode, role, target):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "crash.db")

            fixture = make_fixture(role)
            fixture_path = Path(tmp) / "fixture.json"
            fixture_path.write_text(json.dumps(fixture))

            binding = make_binding(fixture)
            context = binding.context
            store = RecoveryStore(path, mode)

            self.assertIs(
                store.enroll(context.peer_identity),
                True,
            )

            self.assertEqual(
                store.reserve(context, 1),
                "RESERVED",
            )

            self.assertEqual(
                store.prepare_intent(binding),
                "PREPARED",
            )

            self.assertEqual(
                store.acquire_fence(binding),
                1,
            )

            self.assertEqual(
                store.pending_count(),
                1,
            )

            self.assertEqual(
                store.reconcile(binding),
                "WRITER_UNFENCED",
            )

            self.assertTrue(store.integrity())

            process = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--crash-child",
                    path,
                    mode,
                    role.name,
                    target,
                    str(fixture_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )

            self.assertEqual(
                process.returncode,
                -signal.SIGKILL,
                msg=(
                    process.stdout
                    + "\n"
                    + process.stderr
                ),
            )

            self.assertEqual(
                process.stdout.splitlines(),
                [f"CRASH_REACHED:{target}"],
            )

            reopened = RecoveryStore(path, mode)

            self.assertTrue(reopened.integrity())

            db = reopened.connect()
            try:
                self.assertEqual(
                    db.execute(
                        "PRAGMA journal_mode"
                    ).fetchone()[0].upper(),
                    mode,
                )
            finally:
                db.close()

            records = self.snapshot(reopened)
            intent = reopened.read_intent(binding)

            self.assertEqual(
                intent[:6],
                (
                    binding.installation_id,
                    binding.sid,
                    binding.th5,
                    binding.generation,
                    binding.revision,
                    1,
                ),
            )

            self.assertEqual(
                reopened.reserve(context, 1),
                "DUPLICATE",
            )

            if target == "AFTER_COMMIT":
                self.assertEqual(
                    intent[6],
                    "COMMITTED",
                )

                self.assertEqual(
                    reopened.replay_state(context),
                    "CONSUMED",
                )

                self.assertEqual(
                    reopened.pending_count(),
                    0,
                )

                self.assertEqual(
                    records["session"],
                    [(
                        binding.sid,
                        binding.replay_key,
                        context.peer_identity,
                        1,
                        int(role),
                        binding.th5,
                        "ACTIVE",
                    )],
                )

                self.assertEqual(
                    records["wrapped_keys"],
                    [(binding.sid, WRAPPED)],
                )

                self.assertEqual(
                    records["outgoing"],
                    [(binding.sid, 0)],
                )

                self.assertEqual(
                    records["incoming"],
                    [(binding.sid, None)],
                )

                if role is Role.INITIATOR:
                    self.assertEqual(
                        records["completion"],
                        [],
                    )
                else:
                    from integrated_v1 import CACHE_TTL_MS

                    frames = frame_arguments(binding, fixture)

                    self.assertEqual(
                        records["completion"],
                        [(
                            binding.sid,
                            frames["m3"],
                            frames["m4"],
                            NOW + CACHE_TTL_MS,
                        )],
                    )

                self.assertEqual(
                    reopened.reconcile(binding),
                    "COMPLETE",
                )

                self.assertEqual(
                    reopened.reconcile(
                        binding,
                        reported_durable=True,
                    ),
                    "COMPLETE",
                )

                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "ALREADY_COMMITTED",
                )

                self.assertEqual(
                    reopened.finalize_abort(binding),
                    "BLOCKED",
                )

                self.assertIsNone(
                    reopened.acquire_fence(binding)
                )

                self.assertEqual(
                    install(reopened, binding, fixture),
                    "INVALID_INTENT_STATE",
                )

                self.assertEqual(
                    self.snapshot(reopened),
                    records,
                )

                outcome = "COMMITTED"

            else:
                self.assertEqual(
                    intent[6],
                    "PENDING",
                )

                self.assertEqual(
                    reopened.replay_state(context),
                    "RESERVED",
                )

                self.assertEqual(
                    reopened.pending_count(),
                    1,
                )

                for table in TABLES:
                    self.assertEqual(
                        records[table],
                        [],
                        msg=table,
                    )

                self.assertEqual(
                    reopened.reconcile(binding),
                    "WRITER_UNFENCED",
                )

                self.assertEqual(
                    reopened.reconcile(
                        binding,
                        reported_durable=True,
                    ),
                    "CONFLICT",
                )

                self.assertEqual(
                    reopened.finalize_abort(binding),
                    "BLOCKED",
                )

                self.assertIsNone(
                    reopened.acquire_fence(binding)
                )

                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "FENCED",
                )

                self.assertEqual(
                    reopened.read_intent(binding)[5:],
                    (2, "PENDING"),
                )

                self.assertEqual(
                    reopened.replay_state(context),
                    "RECOVERY",
                )

                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "ALREADY_FENCED",
                )

                self.assertEqual(
                    reopened.reconcile(binding),
                    "ABSENT",
                )

                self.assertEqual(
                    install(reopened, binding, fixture),
                    "STALE_FENCE",
                )

                self.assertEqual(
                    reopened.finalize_abort(
                        binding,
                        reported_durable=True,
                    ),
                    "BLOCKED",
                )

                self.assertEqual(
                    reopened.finalize_abort(binding),
                    "ABORTED",
                )

                self.assertEqual(
                    reopened.finalize_abort(binding),
                    "ALREADY_ABORTED",
                )

                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "ALREADY_ABORTED",
                )

                self.assertEqual(
                    reopened.reconcile(binding),
                    "ABORTED",
                )

                self.assertEqual(
                    reopened.replay_state(context),
                    "ABORTED",
                )

                self.assertEqual(
                    reopened.read_intent(binding)[5:],
                    (2, "ABORTED"),
                )

                self.assertEqual(
                    reopened.pending_count(),
                    0,
                )

                self.assertEqual(
                    reopened.reserve(context, 1),
                    "DUPLICATE",
                )

                self.assertEqual(
                    self.snapshot(reopened),
                    records,
                )

                outcome = "ABORTED"

            # A second reopening must preserve the
            # completed recovery decision.
            final = RecoveryStore(path, mode)

            self.assertTrue(final.integrity())

            self.assertEqual(
                final.pending_count(),
                0,
            )

            self.assertEqual(
                final.reconcile(binding),
                (
                    "COMPLETE"
                    if outcome == "COMMITTED"
                    else "ABORTED"
                ),
            )

            self.assertEqual(
                self.snapshot(final),
                records,
            )

            print(
                f"CRASH PASS: {mode} "
                f"{role.name} {target} "
                f"=> {outcome}",
                flush=True,
            )


def make_test(mode, role, checkpoint):
    def test(self):
        self.check_crash(
            mode,
            role,
            checkpoint,
        )

    return test


# Both roles and both SQLite journal modes.
for mode in ("DELETE", "WAL"):
    for role in (Role.INITIATOR, Role.RESPONDER):
        for index, checkpoint in enumerate(
            CHECKPOINTS, 1
        ):
            name = (
                f"test_{mode.lower()}_{role.name.lower()}_"
                f"{index:02d}_{checkpoint.lower()}"
            )

            setattr(
                InstallationCrashRegression,
                name,
                make_test(
                    mode,
                    role,
                    checkpoint,
                ),
            )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--crash-child"]:
        child(*sys.argv[2:])
    else:
        unittest.main(verbosity=2)
