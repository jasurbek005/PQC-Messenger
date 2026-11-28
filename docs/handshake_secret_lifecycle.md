# Handshake Secret Lifecycle and Zeroization

## 1. Metadata

- Project: PQC Messenger
- Version: 0.1
- Development day: 21
- Decision: ADR-HS-001
- Status: Research draft
- Production approval: Not granted

## 2. Ownership policy

Every mutable secret buffer must have
an explicitly defined owner.

Ownership transfer must be documented.

Borrowed buffers must not be retained
beyond the permitted lifetime.

Avoid unnecessary secret copies.

Do not expose mutable secret buffers
through unrestricted public APIs.

## 3. Secret destruction registry

| Secret | Destruction boundary |
|---|---|
| Ephemeral KEM private key | After decapsulation or abort |
| Shared secret | After HKDF Extract |
| PRK | After all required child keys |
| Responder confirmation key | After M2 processing |
| Initiator confirmation key | After M3 processing |
| Responder completion key | After M4 processing |
| Application root | After traffic key derivation |
| Directional traffic keys | After storage ownership transfer |
| HKDF temporary blocks | After use |
| Expected MAC buffer | After verification |

The registry describes logical ownership
and intended destruction boundaries.

It does not guarantee provider-level erasure.

## 4. Ephemeral KEM policy

Generate a fresh ephemeral key pair
for every new initiator handshake.

Never reuse an ephemeral private key
for a different handshake.

Release ephemeral private key references
after decapsulation or abort.

Invoke documented provider destruction
operations when supported.

Do not claim private key zeroization
when the provider does not guarantee it.

PQC-KV-001 remains open.

## 5. HKDF lifecycle

Clear the shared secret after extraction.

Clear intermediate HKDF blocks after use.

Clear PRK after all required derivations.

Clear partially generated output if
derivation fails.

Do not clear a borrowed caller-owned
buffer without an ownership contract.

## 6. Confirmation lifecycle

Use dedicated confirmation keys.

Destroy each owned confirmation key
when no further processing requires it.

Retain exact authenticated message bytes
for permitted retransmission.

Do not retain confirmation keys solely
to reconstruct retransmission messages.

## 7. Application key lifecycle

Derive application keys only in the
appropriate authenticated protocol state.

Transfer keys through the authenticated
installation boundary.

Clear temporary plaintext key buffers
after storage processing completes.

On storage failure, abort activation
and clear owned temporary buffers.

Persistent cleanup and rollback handling
require separate state machine rules.

## 8. Failure handling

Use try/finally for owned secret cleanup.

Handle failures during partial allocation.

Cleanup must be idempotent.

Reject access to destroyed secret objects.

Do not activate a session on failure.

Do not swallow persistence or
cryptographic processing errors.

Do not expose detailed secret-dependent
errors to remote peers.

## 9. Kotlin implementation policy

Use mutable ByteArray for owned
raw secret material where possible.

Use explicit fill(0) cleanup.

Do not use String for raw secret values.

Avoid data classes exposing secret arrays
through generated diagnostic methods.

Avoid unrestricted copying of secret objects.

Secret ownership must be synchronized
with handshake state transitions.

## 10. Logging policy

Never log production private keys,
shared secrets, PRKs or derived keys.

Public synthetic fixtures may be printed
only in dedicated test environments.

Production diagnostics must not contain
secret-dependent buffer dumps.

## 11. JVM limitations

Array cleanup is best-effort.

Garbage collection does not guarantee
secure memory erasure.

Provider objects may contain internal
copies of cryptographic secrets.

JVM optimization, native memory,
crash dumps and operating system
memory handling remain relevant.

Releasing a reference does not prove
that the underlying memory was erased.

## 12. Long-term identity keys

Identity private keys have a separate
long-term storage and rotation lifecycle.

Do not destroy the identity key merely
because an individual handshake ends.

Secure identity persistence, revocation
and device migration remain open.

## 13. Reference validation

Python checks cover owned buffer cleanup,
defensive copying, repeated destruction,
invalid lengths and failure injection.

The model demonstrates that unmanaged
copies survive owned buffer destruction.

Python checks do not establish JVM
or cryptographic provider zeroization.

## 14. Open findings

KS-004: Shared secret ownership.
KS-005: JVM and provider secret copies.
KS-006: Partial output cleanup.
HC-002: Identity private key persistence.
HC-004: Ephemeral key lifecycle.
PQC-KV-001: Provider temporary secret lifecycle.

Independent implementation review
and Android testing remain required.
