# Phase 05 — Android handshake coordinator

One AndroidHandshake.create(context, pin) per attempt, using the current
trusted Pin from AndroidIdentityVault. Use a serialized worker off the UI
thread and outside any caller-owned Room transaction. Do not retain a queued
result across revocation, cancellation or reconnect. The caller owns socket
routing and must close the coordinator in finally.

| Caller | Operation | Result | Next state |
|---|---|---|---|
| A | start() | M1 | WAIT_M2 |
| B | receiveM1(M1) | M2 | WAIT_M3 |
| A | receiveM2(M2) | M3 | WAIT_M4 |
| B | receiveM3(M3) | M4 after local install | ESTABLISHED |
| A | receiveM4(M4) | Unit after local install | ESTABLISHED |
| Either | send(body) or receive(packet) | PQCM bytes or verified plaintext | ESTABLISHED |

The transport must transmit M4 before responder traffic. Local establishment
does not imply peer receipt. Traffic is only exposed through the coordinator.
Wrong-order or overlapping calls are rejected before consuming state. A
failure inside a transition closes that attempt, including invalid traffic.
Close during an in-flight operation suppresses results if it wins before
publication; it does not undo committed writes. Pins are checked on use
and at the state decision, not by a background revocation watcher.
The 60 s monotonic deadline applies during handshake, checked on calls.
An idle worker needs a caller timeout to close and promptly release secrets.

## Replay and recovery boundary

Android uses a synchronous Room insert with conflict-ignore into the v4
replay_states table on the worker. Key prefix pqch1: is followed by the hex
SHA-256 digest from integrated_v1.ContextIdentity.replay_key (domain, role,
local key, peer key, handshake ID). The sentinel is Long.MAX_VALUE. Traffic
counters use a separate pqcm1: prefix. No schema change. A responder claims
only after M1 signature and identity validation, before encapsulation.

This conservative claim is permanent in the current database, including
after cancellation, expiry or uncertain writes. Retry with a fresh M1.
No automatic pruning, quota, rollback protection, cross-store atomicity,
retransmission of a lost M4 or session resumption. Revocation during an
install can leave inactive records. Phase 06 must address recovery. This
patch does not attach ChatActivity or replace the LAN demo transport.

## Checks

HandshakeCoordinatorTest uses real composite signatures and X-Wing, local
encrypted JVM test vaults, memory counters and test claims. HandshakeClaimTest
is for a device using an isolated Room database and a reopen cycle.
