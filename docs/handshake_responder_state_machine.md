# Responder Handshake State Machine

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Context isolation

LISTEN is the responder admission boundary.

Each admitted handshake owns a separate
context with an immutable role, identifier,
peer identity, version, suite, deadline,
trust generation and current state.

One rejected attempt must not terminate
unrelated responder contexts.

## 3. LISTEN and M1 admission

For a candidate M1:

1. Validate canonical framing.
2. Enforce resource and admission limits.
3. Verify the expected responder identity.
4. Resolve the trusted initiator identity.
5. Verify the initiator hybrid signature.
6. Validate the ephemeral X-Wing public key.
7. Atomically reserve the replay identity.
8. Generate a fresh responder nonce.
9. Perform X-Wing encapsulation.
10. Construct and sign S2.
11. Compute TH2 and extract the PRK.
12. Derive confirmation keys and root.
13. Construct MacR and exact M2.
14. Release obsolete temporary secrets.
15. Enter WAIT_M3 before releasing M2.

Unauthenticated messages must not
permanently consume replay identities.

Concurrent admission must not produce
multiple encapsulations for one accepted
handshake reservation.

## 4. WAIT_M3

Retain immutable M1 and M2 transcript data.

Retain K_confirm_I, K_ack_R and K_app_root.

Release the shared secret, PRK and
K_confirm_R after their required use.

For a candidate M3:

1. Validate canonical framing.
2. Check role, state and handshake identifier.
3. Enforce deadline and current policy.
4. Verify MacI using constant-time comparison.
5. Compute TH4.
6. Construct exact M4 and MacA.
7. Compute TH5.
8. Derive directional application keys.
9. Compute the canonical session identifier.
10. Prepare authenticated installation.
11. Release obsolete handshake secrets.
12. Enter COMMITTING.

M4 must remain unreleased.

## 5. COMMITTING

Install the exact authenticated directional
keys without legacy key rederivation.

Coordinate session identity, peer trust,
replay consumption, counter initialization
and exact M4 retransmission data.

The required durable records must be
committed before M4 can be released.

A duplicate M3 during this state must
not initiate a second installation.

The persistence transaction mechanism
remains subject to further specification.

## 6. RECOVERY_REQUIRED

An uncertain commit outcome requires
durable reconciliation.

Do not blindly abort or retry installation.

Do not release M4 or application traffic
until the durable outcome is established.

Temporary secret cleanup must respect
the persistence ownership contract.

The recovery algorithm is deferred to
the atomic activation specification.

## 7. ESTABLISHED

A durable authenticated session exists.

The responder may release exact cached M4.

Temporary handshake secrets are released.

Duplicate authenticated M3 may trigger
retransmission of the original M4, subject
to current policy and retention limits.

Duplicate M3 must not reinstall keys,
consume replay state again or reset counters.

Local establishment does not prove that
the initiator has received M4.

Simultaneous peer activation is not guaranteed.

## 8. ABORTED

Release all owned temporary secrets.

Invalidate pending verification evidence.

Do not release M4.

Do not reactivate the same attempt.

Replay reservation disposition follows
the persistent replay policy.

A new attempt requires a fresh context.

## 9. Retransmission

While WAIT_M3, an exact duplicate of the
previously authenticated M1 may trigger
retransmission of cached M2.

Conflicting M1 must not replace the
authenticated transcript.

During COMMITTING, duplicate M3 must not
release M4 or trigger duplicate installation.

After durable establishment, an exact
duplicate of authenticated M3 may trigger
retransmission of cached M4.

All retransmission requires applicable
policy and resource checks.

Do not repeat encapsulation, signing,
key derivation or MAC generation solely
because of retransmission.

## 10. Secret ownership

M1 processing:
Temporary shared secret, PRK and
confirmation keys.

WAIT_M3:
Initiator confirmation key, responder ACK
key and application root.

COMMITTING:
Directional application keys until
ownership transfer or cleanup.

ESTABLISHED:
No temporary handshake secret ownership.

ABORTED:
No temporary handshake secret ownership.

The long-term identity private key is
owned by the identity subsystem.

## 11. Security invariants

RESP-01: Trusted identity verification.
RESP-02: Signature before encapsulation.
RESP-03: Replay reservation before encapsulation.
RESP-04: Exact M2 retransmission.
RESP-05: MacI before application key derivation.
RESP-06: Durable commit before M4 release.
RESP-07: No duplicate installation.
RESP-08: No duplicate counter initialization.
RESP-09: Failure secret cleanup.
RESP-10: Uncertain commit reconciliation.

## 12. Failure policy

Malformed or unauthenticated input must
not advance authenticated state.

Invalid M3 leaves the pending context
unchanged until a valid M3 or timeout.

A confirmed precommit failure may abort
and release owned temporary secrets.

An uncertain commit outcome must enter
recovery rather than assume failure.

Replay reservation cleanup and retention
are deferred to the replay specification.

## 13. Validation limitations

The reference model uses symbolic messages,
secret names and Boolean verification inputs.

Replay reservation and consumption are
simulated rather than persisted.

The model does not verify actual signatures,
KEM outputs or confirmation MACs.

It does not implement crash recovery,
concurrent admission or durable M4 caching.

The model does not prove physical memory
zeroization or protocol security.

No production approval is granted.
