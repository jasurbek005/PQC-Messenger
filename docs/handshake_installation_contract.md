# Authenticated Session Installation Contract

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Related decisions: ADR-HS-001, ADR-HS-002
- Status: Research draft
- Implementation status: Not implemented
- Production approval: Not granted

## 2. Purpose

Prevent application session installation
without authenticated handshake completion.

The installation path must preserve
identity, transcript, role, key schedule,
replay and persistence bindings.

## 3. Authorization boundary

Only the authenticated handshake
coordinator may issue completion evidence.

Network messages cannot directly create
installation authorization.

A Boolean authenticated flag is not
sufficient production authorization.

A restricted internal capability is
the proposed implementation pattern.

Kotlin visibility alone is not a security
boundary against arbitrary code execution
inside the application process.

## 4. Completion evidence

Required evidence:

- Protocol version and cipher suite.
- Local role.
- Handshake identifier.
- Transcript-derived session identifier.
- Local and authenticated peer identities.
- Final transcript hash TH5.
- Current trust revision.
- Context generation.
- Replay reservation identity.
- Immutable handshake deadline.
- Directional application keys.
- Required responder completion response.

Evidence must be bound to the original
verified handshake context.

## 5. Initiator authorization

The initiator must have verified the
responder identity and hybrid signature.

The responder confirmation MAC and
final acknowledgement MAC must be valid.

The initiator must have constructed
the correct M3 confirmation message.

TH5 must include exact verified
M1, M2, M3 and M4 bytes.

Installation is permitted only from
the authorized COMMITTING context.

## 6. Responder authorization

The responder must have verified the
initiator identity and hybrid signature.

The responder must have verified M3.

Construct the exact M4 response and TH5.

The response must remain unreleased
until durable installation is confirmed.

Required response storage capacity
must be available before installation.

## 7. Evidence ownership

The evidence must be internally issued.

Bind authorization to one context
and one context generation.

Do not allow cross-context reuse.

Use defensive copies for mutable
public protocol metadata.

Transfer secret ownership explicitly.

Do not expose raw traffic keys through
logging, serialization or debug output.

The symbolic Python model does not
implement physical secret ownership.

## 8. Installation validation

Before installation, verify:

- Supported protocol and suite.
- Expected role and handshake identity.
- Expected authenticated peer identity.
- Matching transcript-derived session ID.
- Current trust policy and revision.
- Current context generation.
- Valid replay reservation.
- Unexpired handshake deadline.
- Correct directional key lengths.
- Distinct directional keys.
- Required exact responder M4.

Length validation does not establish
cryptographic authenticity.

## 9. Directional key mapping

Initiator:

Send = K_I2R.
Receive = K_R2I.

Responder:

Send = K_R2I.
Receive = K_I2R.

Do not rederive these keys using the
legacy directional session manager.

## 10. Single-use authorization

An installation authorization may
authorize at most one commit attempt.

Consumption must be coordinated with
context ownership and transaction entry.

A failed attempt must not silently
receive a new authorization.

An uncertain outcome must enter
durable reconciliation.

Do not retry using the same capability.

## 11. Transaction requirements

The installer must wrap the traffic keys
using the approved Keystore mechanism.

The transaction must create the session
and all required security state together.

Revalidate trust, replay and ownership
at the transaction linearization boundary.

The exact synchronization mechanism
requires further concurrency design.

Use create-only installation semantics.

Never overwrite an established session
or reinitialize existing counters.

## 12. Commit outcomes

DURABLE:

The complete expected committed state
has been confirmed.

Allow activation only after the
remaining current policy gates pass.

FAILED:

The transaction is confirmed absent.

Do not activate the session.

Apply the required failure and replay
cleanup policy.

UNKNOWN:

Block traffic and responder M4 release.

Do not retry installation blindly.

Do not delete possibly committed records.

Require durable reconciliation.

## 13. Secret cleanup

The installer owns transferred temporary
traffic key buffers during installation.

Release temporary key material after
wrapping and the required ownership transfer.

On failure, release owned secret buffers.

Do not destroy buffers still owned by
an executing worker.

Recovery must not depend on retaining
plaintext handshake traffic keys.

## 14. Legacy isolation

Authenticated session installation
must not call legacy createSession.

The authenticated traffic path must
not load keys from legacy storage.

Legacy session records must not be
treated as authenticated completion.

## 15. Validation limitations

The reference model uses symbolic
identities, messages and traffic keys.

Verification is represented by flags.

Authorization uses Python object identity.

The model does not prove that an
application process cannot forge evidence.

No real cryptographic verification,
Keystore wrapping or database transaction
is performed.

No concurrent trust revision race,
worker cancellation or process death
is tested.

Production approval is not granted.
