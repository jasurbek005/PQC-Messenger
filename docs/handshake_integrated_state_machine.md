# Integrated Authenticated Handshake State Machine

Version: 0.1
Status: Research Draft
Phase: 11.7.9.2
Production approval: NOT GRANTED

## 1. Purpose

Integrate protocol processing, authentication,
concurrency ownership, replay protection, resource
admission, trust validation and atomic activation
into one coherent reference architecture.

Existing reference implementations remain unchanged.

## 2. Reference Dependencies

- handshake_binary_spec.md
- handshake_signature_spec.md
- handshake_transcript_spec.md
- handshake_hkdf_spec.md
- handshake_key_labels.md
- handshake_confirmation_spec.md
- handshake_application_keys.md
- handshake_secret_lifecycle.md
- handshake_replay_policy.md
- handshake_resource_policy.md
- handshake_persistence_decision.md
- handshake_installation_contract.md
- handshake_commit_recovery.md
- handshake_recovery_alignment.md
- handshake_concurrency_review.md

Executable cryptographic reference:

- tests/handshake/reference_v1.py

Existing recovery alignment decisions supersede
conflicting earlier reference behavior.

## 3. Security Boundary

The integrated Python model is a research artifact.

Real HMAC-SHA256, HKDF, transcript hashing and
canonical message parsing shall reuse reference_v1.

KEM and signature operations require explicit
injected cryptographic adapters.

Synthetic adapters shall be clearly identified.
Synthetic success shall not establish production
authentication or post-quantum security.

No network input may directly authorize installation.

## 4. Protocol States

Initiator protocol states:

- IDLE
- WAIT_M2
- WAIT_M4
- COMMITTING
- RECOVERY_REQUIRED
- ESTABLISHED
- ABORTED

Responder protocol states:

- PRE_M2
- WAIT_M3
- COMMITTING
- RECOVERY_REQUIRED
- ESTABLISHED
- ABORTED

LISTEN belongs to the responder admission service,
not to an authenticated handshake context.

## 5. Operation States

Operation state is distinct from protocol state.

- IDLE
- QUEUED
- RUNNING
- READY
- CANCEL_PENDING
- ABORT_PENDING
- COMMITTING
- RECOVERY_REQUIRED
- TERMINAL

Only explicitly permitted combinations of protocol
state and operation state may exist.

The coordinator owns all state transitions.

## 6. Canonical Replay Identity

ReplayKey = SHA256(
    ASCII("PQC-Messenger-HS-v1-Replay")
    || U8(local_role)
    || local_identity_public_key
    || peer_identity_public_key
    || handshake_id
)

Role 1 represents the initiator.
Role 2 represents the responder.

Identity public keys are exactly 1984 bytes.
Handshake IDs are exactly 32 bytes.

Both roles use the same canonical key construction.

Raw handshake IDs are not authenticated identities
and must not independently authorize routing.

Ambiguous context resolution fails closed.

## 7. Operation Tickets

Every asynchronous operation has a unique ticket.

Ticket fields:

- context identity
- canonical replay key
- attempt generation
- operation identity
- expected protocol state
- trust revision
- monotonic deadline

A completion must match the current ticket.

Reusing a scheduler job identifier must not allow
a previous operation to complete a newer operation.

Successful worker completion does not independently
authorize durable installation.

## 8. Initiator Processing

I01: Create fresh handshake ID and ephemeral KEM
material. Bind the intended trusted responder.

I02: Construct and sign canonical M1. Reserve the
initiator replay identity before publishing M1.

I03: In WAIT_M2, validate M2 framing, handshake ID,
trusted responder binding and responder signature.

I04: Perform decapsulation through the adapter.
Derive candidate confirmation keys.

I05: Verify MacR using the actual transcript.

Invalid MacR discards candidate secrets while
retaining the original ephemeral material until
valid completion, cancellation or deadline.

Local fatal failures follow the abort path.

I06: Construct and cache exact M3. Transition
to WAIT_M4 only after successful MacR verification.

I07: Validate M4 framing, handshake ID and MacA.

I08: Derive directional application keys from TH5.

I09: Create internal authenticated installation
evidence and enter the durable activation path.

I10: Enter ESTABLISHED only after reconciliation
and current policy validation.

## 9. Responder Processing

R01: Validate M1 framing and intended responder.

R02: Validate the trusted initiator binding,
initiator signature and KEM public key.

R03: Reserve canonical replay identity and
resource capacity before encapsulation.

R04: Enter PRE_M2 after authenticated admission.
Issue a context-bound operation ticket before
encapsulation. Encapsulate through the adapter
and construct the signed M2 response with MacR.

Revalidate the exact ticket, trust revision and
deadline before accepting the candidate result.
PRE_M2 does not authorize M3 processing.

R05: Cache exact M1 and M2. Enter WAIT_M3.

R06: Validate M3 framing, handshake ID and MacI.

R07: Construct exact M4 and derive application
keys using the completed transcript TH5.

R08: Create internal authenticated installation
evidence and enter the durable activation path.

R09: Enter ESTABLISHED only after reconciliation
and current policy validation.

R10: Publish M4 only through the publication gate.

## 10. Secret Ownership

Each mutable secret has one logical owner.

Allowed owners:

- COORDINATOR
- CRYPTO_WORKER
- COMMIT_WORKER
- NONE

Cancellation must not wipe worker-owned secrets.

Ownership returns before cleanup or final abort.

Stale results cannot advance protocol state.

Mutable secret buffers are wiped on release where
possible. Python and JVM provider copies are not
guaranteed to be physically erased.

## 11. Commit Authorization

Before entering COMMITTING, revalidate:

- exact context and replay identity
- current attempt generation
- operation identity
- expected protocol state
- current trust revision
- deadline
- exclusive secret ownership
- authenticated installation evidence
- durable installation intent

Installation evidence must originate from verified
protocol processing, not caller-supplied Booleans.

Capabilities are single-use and context-bound.

Trust, reservation, intent and writer fencing must
also be validated at the database transaction
linearization boundary.

## 12. Unified Durable Store

Use one authoritative database for:

- trust revisions
- replay reservations and tombstones
- installation intents
- writer fencing
- session metadata
- wrapped directional keys
- outgoing counters
- incoming replay counters
- responder completion records

Installation intent binds role, replay identity,
session ID, identities, TH5, generation, trust
revision and a unique installation identifier.

The accepted Unified Room Transaction ADR remains
the production architecture direction.

The Python reference uses host SQLite only.

## 13. Atomic Activation

A single installation transaction shall:

1. Validate current trust and writer authority.
2. Validate exact intent and replay reservation.
3. Insert create-only session metadata.
4. Insert wrapped directional key records.
5. Initialize outgoing counter to zero.
6. Initialize incoming counter as not received.
7. Store exact M4 for the responder.
8. Consume the canonical replay reservation.
9. Mark the installation intent committed.

Partial installation must not authorize traffic.

Duplicate installation must never reset counters.

Reference key wrapping placeholders must be
explicitly synthetic and must not be represented
as production encrypted key storage.

## 14. Cancellation and Recovery

Cancellation before commit invalidates generation.

Pending worker ownership must be resolved before
secret cleanup and durable abort finalization.

Cancellation during commit enters RECOVERY_REQUIRED.

Cancellation does not imply transaction rollback.

Recovery requires confirmed writer termination
or a validated durable writer fence.

Reconcile using one consistent database snapshot.

Complete and valid installation may establish.

Absent installation requires durable abort.

Partial, conflicting or corrupt installation
remains blocked.

A reported durable commit followed by an absent
installation is a conflict, not an ordinary abort.

No blind installation retry is permitted.

## 15. Trust and Revocation

Trust revision validation occurs at worker return,
commit entry and database installation.

Trust revocation and session revocation share
one database writer transaction.

Retrust must not revive an old session.

Trust revisions must remain exact bounded integers.

Overflow must fail closed without leaving an
overflowed identity trusted for new admission.

An old admission Boolean cannot authorize later
publication.

Trust mutation authentication and rollback
resistance remain explicit production requirements.

## 16. Publication Gate

No M4 or application traffic may be authorized
before durable local activation.

Publication authorization binds session identity,
trust revision, operation identity and generation.

Responder retransmission requires exact cached M3
and exact committed M4.

Initial M4 publication and retransmission are
distinct operations.

Publication and revocation require a defined
linearization order.

Reference publication is a modeled event only.

Already transmitted bytes cannot be recalled.
Real network in-flight behavior requires a
separate production policy and validation.

## 17. Resource Limits

Provisional research limits:

- maximum handshake frame: 8601 bytes
- handshake deadline: 60000 milliseconds
- global pending and recovery contexts: 64
- pending and recovery contexts per peer: 2
- running cryptographic operations: 4
- queued cryptographic operations: 16
- retransmission interval: 2000 milliseconds
- maximum retransmissions per stage: 5
- completion cache lifetime: 300000 milliseconds
- completion cache capacity: 256

Recovery contexts retain pending capacity.

Cache capacity must be reserved before activation.

Scheduler rejection after replay reservation
requires safe durable cleanup.

Expired cache entries must not delete replay
tombstones or reset established counters.

These limits require device benchmarking.

## 18. Lock Discipline

Avoid cryptographic provider calls, database
operations and network operations under global
coordinator locks.

Never wait for a worker while holding a lock
required by that worker.

Database transactions must not call back into
the coordinator.

Revalidate operation tickets after external work.

Production Actor versus Mutex selection remains
deferred.

## 19. Integrated Security Invariants

ISI-01: Only authenticated protocol transitions
may authorize installation.

ISI-02: Stale operations cannot advance state.

ISI-03: Worker-owned secrets cannot be wiped by
another logical owner.

ISI-04: Both roles use canonical replay identity.

ISI-05: Installation is create-only and atomic.

ISI-06: Uncertain commit requires reconciliation.

ISI-07: Recovery cannot race an unfenced writer.

ISI-08: Duplicate installation preserves counters.

ISI-09: Revoked trust cannot authorize new traffic.

ISI-10: M4 requires durable responder activation.

ISI-11: Retransmission preserves exact frame bytes.

ISI-12: Resource admission remains bounded.

ISI-13: Recovery retains resource reservations.

ISI-14: Synthetic adapters never imply real
post-quantum authentication.

ISI-15: Legacy session APIs cannot authorize
authenticated handshake installation.

ISI-16: Invalid MacR does not publish candidate
transcript state or extend the deadline.

ISI-17: Trust revision overflow fails closed.

ISI-18: Ambiguous routing fails closed.

## 20. Required Integrated Tests

IT-01: Successful initiator and responder lifecycle.
IT-02: Matching TH5 and session identifiers.
IT-03: Opposite directional key mapping.
IT-04: Invalid signature rejection.
IT-05: Invalid MacR candidate cleanup.
IT-06: Invalid MacI and MacA rejection.
IT-07: Cross-context message rejection.
IT-08: Canonical replay isolation for both roles.
IT-09: Duplicate frame handling.
IT-10: Stale worker completion rejection.
IT-11: Stale scheduler completion rejection.
IT-12: Trust change after READY.
IT-13: Deadline expiration before commit.
IT-14: Cancellation while worker owns secrets.
IT-15: Cancellation during durable commit.
IT-16: Duplicate installation and counter retention.
IT-17: Absent installation recovery.
IT-18: Partial installation rejection.
IT-19: Writer fencing during recovery.
IT-20: Trust revocation before activation.
IT-21: Trust revocation after activation.
IT-22: Retrust cannot revive old sessions.
IT-23: Trust revision overflow.
IT-24: M4 publication and revocation ordering.
IT-25: Exact M3 retransmission binding.
IT-26: Global and per-peer resource saturation.
IT-27: Scheduler rejection after reservation.
IT-28: Recovery capacity retention.
IT-29: Completion cache expiry and capacity.
IT-30: Existing reference regression preservation.

## 21. Remaining Production Blockers

- Real Android handshake coordinator.
- Real hybrid KEM and signature integration.
- Room schema and migration.
- Android Keystore authenticated key wrapping.
- Durable writer fencing across process recovery.
- Network publication and revocation policy.
- Persistent rollback resistance.
- Replay tombstone exhaustion policy.
- Authenticated trust management.
- Android coroutine cancellation validation.
- Android process-death and durability testing.
- Independent security assessment.

## 22. Acceptance Criteria

This specification is a research draft.

Structural validation does not prove security.

Implementation and integrated adversarial tests
are required before reference acceptance.

Android production approval requires separate
implementation, validation and independent review.
