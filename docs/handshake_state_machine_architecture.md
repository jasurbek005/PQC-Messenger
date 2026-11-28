# Authenticated Handshake State Machine Architecture

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Architecture

The initiator and responder have separate
handshake state machines.

Each accepted handshake has an isolated
context and immutable role.

State changes must be serialized.

A received message must not directly
produce an authenticated state transition.

Cryptographic and policy verification
must precede internal verified events.

## 3. Initiator states

IDLE
WAIT_M2
WAIT_M4
COMMITTING
ESTABLISHED
ABORTED

## 4. Responder states

LISTEN
WAIT_M3
COMMITTING
ESTABLISHED
ABORTED

LISTEN represents the responder admission
boundary, not a shared mutable handshake.

## 5. Initiator transitions

IDLE + START -> WAIT_M2

WAIT_M2 + M2_VERIFIED -> WAIT_M4

WAIT_M4 + M4_VERIFIED -> COMMITTING

COMMITTING + COMMIT_OK -> ESTABLISHED

## 6. Responder transitions

LISTEN + M1_VERIFIED -> WAIT_M3

WAIT_M3 + M3_VERIFIED -> COMMITTING

COMMITTING + COMMIT_OK -> ESTABLISHED

## 7. Verified event requirements

START requires trusted peer identity
selection and fresh ephemeral material.

M1_VERIFIED requires canonical framing,
trusted identity, signature verification,
replay admission and KEM input validation.

M2_VERIFIED requires expected handshake ID,
trusted responder signature verification,
successful decapsulation and valid MacR.

M3_VERIFIED requires expected handshake ID,
correct pending state and valid MacI.

M4_VERIFIED requires expected handshake ID,
correct pending state and valid MacA.

These events are internal capabilities.

Untrusted callers must not be allowed
to manufacture verified events.

## 8. Activation gate

COMMIT_OK requires durable completion
of the authenticated installation operation.

It must not be emitted merely because
key derivation succeeded.

Responder M4 release requires durable
commit of the session and replay state.

Initiator activation requires verified M4
and successful durable installation.

The transaction and recovery mechanism
remains subject to further specification.

## 9. Failure transitions

FAILURE, TIMEOUT and CANCEL may terminate
a pending handshake.

A confirmed pre-commit failure transitions
to ABORTED and releases owned secrets.

An uncertain commit outcome requires
recovery and reconciliation.

Do not assume a transaction failed merely
because an exception or timeout occurred.

The abstract model does not yet represent
uncertain commit outcomes.

## 10. Terminal states

ESTABLISHED and ABORTED are terminal
for handshake state transitions.

Established session closure is a separate
session lifecycle operation.

Duplicate messages must not reactivate
a completed handshake or reset counters.

Authenticated retransmission may be handled
without changing the terminal state.

## 11. Invalid events

Unexpected events must not advance
authenticated protocol state.

The exact policy for dropping messages,
aborting attempts and handling duplicates
will be specified separately.

An invalid network message must not
automatically terminate unrelated sessions.

## 12. Concurrency requirements

Serialize transitions per handshake.

Prevent concurrent verification from
producing duplicate activation.

Protect state checks and state updates
against time-of-check/time-of-use races.

Persistent uniqueness and transaction
constraints remain mandatory.

## 13. Secret ownership

Secret ownership follows the handshake
state and permitted transition boundaries.

Cleanup must follow the requirements in
handshake_secret_lifecycle.md.

Do not retain ephemeral keys solely
for retransmission.

## 14. Open design requirements

- Exact transition guards and actions.
- Duplicate and conflicting message handling.
- Replay reservation and consumption.
- Handshake timeout and resource limits.
- Transactional activation.
- Uncertain commit recovery.
- Crash recovery and rollback handling.
- Concurrent handshake isolation.
- Authenticated installation API.
- Adversarial state machine testing.

## 15. Validation limitations

The reference model checks an abstract
state transition table.

It assumes verified events are trustworthy.

It does not verify real signatures,
KEM outputs or confirmation MACs.

It does not execute storage transactions.

The model is not a production state machine
or a formal protocol security proof.
