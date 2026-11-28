# Handshake Transition Guards and Actions

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Guard registry

G01: Canonical framing.
G02: Protocol version.
G03: Cipher suite.
G04: Expected role.
G05: Expected state.
G06: Handshake context identifier.
G07: Trusted identity.
G08: Valid hybrid signature.
G09: Valid KEM input and operation.
G10: Valid confirmation MAC.
G11: Replay policy.
G12: Resource policy.
G13: Handshake deadline.
G14: Durable commit.
G15: Secret ownership.
G16: Fresh ephemeral material.

Guards represent internal verification
results bound to a specific context.

Network peers must never provide
trusted guard results directly.

## 3. START

Required guards:

G04 G05 G07 G11 G12 G13 G15 G16.

Actions:

- Resolve the trusted responder identity.
- Allocate a fresh handshake identifier.
- Generate fresh ephemeral X-Wing keys.
- Construct and sign canonical M1.
- Cache immutable M1 bytes.
- Establish the pending initiator context.
- Enter WAIT_M2 before releasing M1.

Failure must release owned secret material.

## 4. M1_VERIFIED

Required guards:

G01 G02 G03 G04 G05 G06 G07 G08
G09 G11 G12 G13 G15.

Actions:

- Validate canonical M1.
- Check admission and resource policy.
- Resolve and verify trusted initiator.
- Verify the expected responder identity.
- Verify the hybrid initiator signature.
- Validate the ephemeral KEM public key.
- Reserve the handshake replay identity.
- Generate fresh responder nonce.
- Perform X-Wing encapsulation.
- Construct and sign S2.
- Derive confirmation keys and root.
- Construct and cache M2.
- Enter WAIT_M3 before releasing M2.

Replay admission must be atomic before
expensive processing can be duplicated.

Untrusted messages must not permanently
consume authenticated replay identities.

## 5. M2_VERIFIED

Required guards:

G01 G02 G03 G04 G05 G06 G07 G08
G09 G10 G11 G12 G13 G15.

Actions:

- Validate canonical M2.
- Match the pending handshake context.
- Verify trusted responder identity.
- Verify responder signature over M1 and B2.
- Perform decapsulation only after signature
  and context validation.
- Compute TH2 and derive required keys.
- Verify MacR.
- Compute TH3.
- Construct and cache M3.
- Release no-longer-required secrets.
- Enter WAIT_M4 before releasing M3.

Decapsulation success alone is not
authentication or key confirmation.

## 6. M3_VERIFIED

Required guards:

G01 G02 G03 G04 G05 G06
G10 G11 G12 G13 G15.

Actions:

- Validate canonical M3.
- Match the pending responder context.
- Verify MacI.
- Compute TH4.
- Construct the exact M4 bytes.
- Compute TH5.
- Derive directional application keys.
- Prepare authenticated installation.
- Enter COMMITTING.

M4 must not be released before
durable commit succeeds.

## 7. M4_VERIFIED

Required guards:

G01 G02 G03 G04 G05 G06
G10 G11 G12 G13 G15.

Actions:

- Validate canonical M4.
- Match the pending initiator context.
- Verify MacA.
- Compute TH5.
- Derive directional application keys.
- Prepare authenticated installation.
- Enter COMMITTING.

No application session is active yet.

## 8. COMMIT_OK

Required guards:

G04 G05 G06 G07 G11 G14 G15.

Actions:

- Confirm the committed session identity.
- Confirm directional key installation.
- Confirm replay state consumption.
- Confirm counter initialization.
- Reconcile the current trust policy.
- Release temporary owned secrets.
- Enter ESTABLISHED.

The responder may release its cached M4
only after durable completion.

COMMIT_OK must represent a context-bound
durable transaction outcome.

It must not be a caller-supplied Boolean.

## 9. Verification ordering

Cheap framing, state and resource checks
must precede expensive cryptography.

Signature verification must precede
initiator decapsulation.

Confirmation verification must precede
authenticated application installation.

Replay admission and final consumption
are separate operations.

Trust and replay conditions must remain
valid at the final installation boundary.

Guard identifiers are not an execution
ordering specification.

## 10. Failure policy

A rejected message must not advance
authenticated handshake state.

An unauthenticated malformed message
must not automatically abort a valid
pending handshake.

A fatal local failure may abort an attempt
after required cleanup.

Uncertain persistence outcomes require
reconciliation rather than blind abort.

Do not emit COMMIT_OK on partial writes.

## 11. Concurrency

Guard evidence must be bound to:

- Handshake identifier.
- Immutable role.
- Expected state.
- Exact authenticated message bytes.
- Relevant trust policy.
- Current context generation.

State changes must invalidate stale
verification results where appropriate.

Prevent time-of-check/time-of-use races.

The final state check and installation
must be coordinated with durable replay
and uniqueness constraints.

## 12. Retransmission

Duplicate handling is separate from
new authenticated state transitions.

Reuse exact cached response bytes.

Do not regenerate ephemeral material,
signatures, MACs or application keys
solely because of retransmission.

Never reset counters on duplicate
completed handshake messages.

## 13. Reference validation limitations

The Boolean model checks all possible
combinations of 16 guard flags for each
of the seven normal transitions.

It assumes guard results are truthful.

It does not validate actual signatures,
KEM operations, MACs or database writes.

It does not model verification ordering,
stale capabilities or concurrent races.

A successful Boolean guard combination
does not prove protocol security.

## 14. Open integration requirements

- Typed internal verification evidence.
- Context-bound transition capabilities.
- Persistent replay reservation.
- Atomic authenticated installation.
- Uncertain commit reconciliation.
- Trust revocation synchronization.
- Timeout and resource enforcement.
- Concurrent state transition isolation.
- Kotlin and Android implementation tests.
