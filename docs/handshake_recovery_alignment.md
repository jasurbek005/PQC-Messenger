# Handshake Recovery Alignment

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Protocol version: 1
- Related decisions: ADR-HS-001, ADR-HS-002
- Status: Research draft
- Implementation status: Not implemented
- Production approval: Not granted

## 2. Specification precedence

This document refines the earlier initiator,
responder, resource and recovery models.

Where simplified earlier models conflict
with these recovery requirements, use the
requirements in this document.

Historical model results remain historical
evidence, not validation of revised behavior.

## 3. RA-001: Uncertain commit interruption

Both roles must use equivalent commit
interruption and reconciliation rules.

COMMITTING must not transition directly
to terminal ABORTED on timeout,
cancellation or an unknown exception.

Enter RECOVERY_REQUIRED.

Block application traffic and M4 release.

Confirm that the previous writer cannot
commit later before resolving absence.

A confirmed absent installation requires
durable replay abort disposition.

A matching committed installation requires
current activation policy validation.

Never reset counters during reconciliation.

## 4. RA-002: Invalid responder confirmation

An attacker may modify the MacR field
without modifying the signed S2 bytes.

A valid responder signature alone does
not authenticate the received MacR.

An invalid MacR must not automatically
destroy the pending initiator context.

Drop the invalid response.

Destroy candidate shared secret,
candidate PRK and candidate derived keys.

Retain the original ephemeral private
key while the pending attempt remains valid.

Do not publish candidate transcript state.

Do not cache an invalid response as
the accepted immutable M2.

A subsequent valid M2 may be processed
within the original deadline and budget.

## 5. Local failure distinction

Distinguish invalid network input from
a confirmed fatal local provider failure.

Malformed or unauthenticated packets
must not directly authorize terminal abort.

Fatal local failure requires safe cleanup
and durable replay disposition.

Provider failure classification must be
specified during implementation.

Do not assume every decapsulation
exception is a fatal local failure.

## 6. Invalid response resource limits

Repeated invalid responses must not
extend the original handshake deadline.

Repeated candidate decapsulation work
must remain subject to bounded admission,
per-context processing limits and worker
ownership rules.

The exact invalid-response work budget
remains a separate design requirement.

The invalid MacR correction does not
eliminate denial-of-service risk.

## 7. RA-003: Canonical replay scope

Use the replay identity defined by the
handshake replay policy:

SHA256(
    ASCII("PQC-Messenger-HS-v1-Replay")
    || U8(local_role)
    || local_identity_public_key
    || peer_identity_public_key
    || handshake_id
)

Role identifiers:

1 = Initiator.
2 = Responder.

Both identity public keys are 1984 bytes.

The handshake identifier is 32 bytes.

The replay key is 32 bytes.

Version and suite are fixed by the
version-1 domain and suite definition.

## 8. Resource registry alignment

Authenticated pending and recovery
contexts must use the canonical replay
identity as their primary registry key.

Do not use the raw handshake identifier
as the sole authenticated registry key.

The earlier global raw identifier model
is superseded by this requirement.

Global capacity limits still apply across
all pending and recovery contexts.

Per-peer limits apply to the authenticated
peer identity, not attacker-supplied labels.

## 9. Incoming message routing

M2, M3 and M4 do not contain both
identity public keys.

Transport routing must therefore bind
incoming frames to the correct context.

A raw handshake identifier may be used
as a lookup hint, not authentication.

Ambiguous context selection must fail
closed rather than choosing arbitrarily.

The transport routing design remains open.

## 10. Durable intent identity

Durable installation intents and replay
reservations must share the canonical
authenticated replay identity.

The intent must bind the expected SID,
role, final transcript and installation
identifier.

The SQLite crash model uses one fixed
synthetic identifier.

That model does not validate the final
multi-peer replay registry schema.

## 11. Responder completion alignment

Verify M3 before preparing M4.

Persist the exact M4 response in the
atomic activation transaction.

Release M4 only after confirming
durable installation and current policy.

During uncertain commit, duplicate M3
must not release M4.

After confirmed installation, only the
exact accepted M3 may request cached M4.

Apply retention and response budgets.

Do not reinstall session keys.

## 12. Initiator completion alignment

Verify M4 before preparing installation.

Persist the authenticated session through
the unified activation transaction.

Do not activate on receipt of M4 alone.

During uncertain commit, duplicate M4
must not trigger another installation.

After confirmed installation, duplicate M4
must not reset counters or session state.

## 13. Recovery and trust

Recovery must not restore authorization
solely from historical trust metadata.

Current trust and session policy must
be checked at the relevant boundary.

Trust revocation and worker ownership
require a coordinated concurrency model.

## 14. Cache retention

Completed response cache expiration
must not reopen replay state.

Distinguish legitimate response expiration
from a missing required completion record.

An established session must not require
permanent retention of its M4 response.

The durable expiry representation and
reboot handling remain open.

## 15. Validation limitations

The alignment model is sequential.

Authentication is represented by flags.

Secret cleanup is represented by
symbolic ownership state.

The replay key calculation is real
SHA-256 over synthetic public inputs.

No real cryptographic handshake occurs.

No database operation is performed.

No concurrent worker is exercised.

The earlier SQLite tests do not establish
the revised multi-peer schema.

Production approval is not granted.
