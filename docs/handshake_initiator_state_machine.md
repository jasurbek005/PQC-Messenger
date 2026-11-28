# Initiator Handshake State Machine

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Context

Each initiator attempt owns an isolated
handshake context.

The context binds the immutable role,
handshake identifier, expected peer identity,
protocol version, suite, trust generation,
deadline and current state.

Verified evidence must not be transferable
between different handshake contexts.

## 3. IDLE

Resolve the trusted responder identity.

Enforce admission and resource policy.

Allocate a fresh handshake identifier.

Generate a fresh ephemeral X-Wing key pair.

Construct and sign canonical M1.

Cache exact immutable M1 bytes.

Enter WAIT_M2 before releasing M1.

A new attempt requires a new context.

## 4. WAIT_M2

Retain the ephemeral private key and
immutable original M1.

For a candidate M2:

1. Validate canonical framing.
2. Check role, state and handshake identifier.
3. Enforce deadline and resource policy.
4. Resolve the expected trusted responder.
5. Verify the responder hybrid signature.
6. Validate KEM ciphertext and decapsulate.
7. Compute TH2 and extract the PRK.
8. Derive confirmation keys and root.
9. Verify MacR using constant-time comparison.
10. Compute TH3.
11. Construct and cache exact M3 bytes.
12. Release obsolete secret material.
13. Enter WAIT_M4 before releasing M3.

Signature verification must precede
decapsulation.

Decapsulation alone does not authenticate
the responder.

## 5. WAIT_M4

Retain the ACK verification key and
application root.

Retain required immutable transcript
and retransmission data.

Do not retain the ephemeral private key,
shared secret, PRK or obsolete confirmation
keys solely for retransmission.

For a candidate M4:

1. Validate canonical framing.
2. Check role, state and handshake identifier.
3. Enforce current trust and replay policy.
4. Verify MacA.
5. Compute TH5.
6. Derive directional application keys.
7. Compute the canonical session identifier.
8. Prepare authenticated installation.
9. Release obsolete handshake secrets.
10. Enter COMMITTING.

No application session is active yet.

## 6. COMMITTING

Install the exact authenticated directional
application keys.

Do not rederive them through the legacy
session creation API.

The installation boundary must coordinate
session identity, replay consumption,
trust policy and counter initialization.

A durable successful commit is required
before local activation.

Partial writes must not emit COMMIT_OK.

## 7. RECOVERY_REQUIRED

This is a proposed additional state
for an uncertain commit outcome.

It refines the earlier abstract state
machine architecture.

It is not equivalent to ABORTED.

Do not retry installation blindly.

Do not reset counters.

Do not release application traffic until
the durable outcome has been reconciled.

Release temporary in-memory secrets when
safe under the persistence ownership contract.

Recovery must use authenticated durable
records rather than assume an in-memory
flag represents the transaction result.

The complete recovery algorithm is deferred
to the atomic activation specification.

## 8. ESTABLISHED

The authenticated installation completed.

Temporary handshake secrets are released.

Application keys are owned by session
storage and authorized session operations.

Duplicate M4 must not reinstall the session
or initialize counters again.

Session closure is a separate operation.

## 9. ABORTED

Release all owned temporary secrets.

Invalidate pending verification evidence.

Do not reactivate the same attempt.

Replay reservation disposition follows
the persistent replay policy.

A new attempt requires fresh ephemeral
material and a new handshake identifier.

## 10. Retransmission

While WAIT_M2, retransmit exact cached M1.

While WAIT_M4, an exact duplicate of the
previously authenticated M2 may trigger
retransmission of cached M3.

Recheck applicable deadline and policy.

Conflicting M2 must not replace the
authenticated transcript.

Do not repeat decapsulation, signing,
key derivation or confirmation generation
solely because of retransmission.

## 11. Failure handling

Malformed or unrelated network messages
must not advance authenticated state.

Invalid unauthenticated messages should
not automatically destroy unrelated contexts.

The reference model aborts after a simulated
KEM failure or MacR failure following
successful responder signature verification.

The final failure policy must consider
denial-of-service and retransmission behavior.

A rejected M4 leaves the pending context
unchanged until timeout or a valid M4.

Unknown persistence outcomes require
reconciliation rather than blind abort.

## 12. Secret ownership

WAIT_M2:
Ephemeral private key.

M2 processing:
Temporary shared secret, PRK and
confirmation keys.

WAIT_M4:
ACK key and application root.

COMMITTING:
Directional application keys until
ownership transfer or cleanup.

ESTABLISHED:
No temporary handshake secret ownership.

ABORTED:
No temporary handshake secret ownership.

The ownership model does not establish
physical JVM memory zeroization.

## 13. Security invariants

INIT-01: Fresh ephemeral material.
INIT-02: Immutable M1.
INIT-03: Signature before decapsulation.
INIT-04: MacR before M3 release.
INIT-05: MacA before installation.
INIT-06: Durable commit before activation.
INIT-07: Exact retransmission.
INIT-08: No duplicate counter initialization.
INIT-09: Failure cleanup.
INIT-10: Uncertain commit reconciliation.

## 14. Validation limitations

The Python model uses symbolic messages,
secret names and Boolean verification inputs.

It does not perform actual cryptography.

It does not execute persistent transactions.

Freshness is assumed rather than measured.

It does not implement the recovery algorithm,
concurrent transitions or deadline enforcement.

Its duplicate counters are simulated.

No production approval is granted.
