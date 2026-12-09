# Managed transaction operation parameters and results v1

Status: PROPOSED
Stage: IP-002-E
Scope: Linux host research
Baseline: 9141c4ddb6130083eb4643dd858379b694c6765d

## Parameter convention

The proposed managed API takes an exact built-in tuple of positional
parameters. Validate the operation ID, method, transaction mode, tuple
arity and values before executing the operation. The empty tuple is ().
A one-element tuple is written (value,).

peer uses require_bytes(peer, IDENTITY_SIZE, "peer").
context must have exact type ContextIdentity and satisfy its canonical
role, identity and handshake ID invariants. Derive replay_key from
context. The caller does not supply the key independently.
revision uses require_revision, including its canonical integer check
and inclusive range from 1 through MAX_REVISION.

## Operation contracts

| ID | Operation | Parameters | Materialized result |
|---|---|---|---|
| OP-001 | enroll | (peer,) | bool indicating whether a trust row was inserted |
| OP-002 | trust_snapshot | (peer,) | (revision, trusted, exhausted) or None if absent |
| OP-003 | revoke | (peer,) | bool according to the existing revocation rules |
| OP-004 | retrust | (peer,) | bool indicating whether trust was restored |
| OP-005 | reserve | (context, revision) | one reservation status string |
| OP-006 | replay_state | (context,) | one replay state string or None if absent |
| OP-007 | pending_count | () | nonnegative int counting RESERVED and RECOVERY rows |
| OP-008 | integrity | () | bool in the existing diagnostic fixture |

## Result and transaction semantics

For trust_snapshot the tuple contains an integer revision followed
by two integer flags, each 0 or 1, in the order trusted, exhausted.

For reserve the result vocabulary is UNTRUSTED, DUPLICATE,
GLOBAL_LIMIT, PEER_LIMIT and RESERVED. Preserve the existing decision
order. The trust check, duplicate check, global and peer capacity
checks and insertion belong to the same write transaction.
GLOBAL_LIMIT is 64 and PEER_LIMIT is 2.

For replay_state the stored state vocabulary is RESERVED, RECOVERY,
CONSUMED and ABORTED. None denotes an absent row.

At MAX_REVISION, retrust on an existing untrusted, unexhausted peer
can set exhausted and return False. Preserve this effect.
All write results are provisional until verified commit. A returned
business result is distinct from an exception during completion.

READ operations use read in an eligible READ or WRITE transaction.
WRITE operations use write in a WRITE transaction. OP-008 remains
reserved for separate diagnostic authorization. Its inclusion in
this inventory grants no dispatch through read or write.

## Baseline behavior clarified by static review

For enroll, an existing peer retains its current revision and flags.
Enrollment cannot restore trust to an existing peer.

For revoke, reject a missing or exhausted row first. At MAX_REVISION,
set trusted=0 and exhausted=1 and return True, even for an untrusted
row. Below the maximum, an untrusted row returns False. Otherwise
increment revision, set trusted=0 and return True.

For retrust, reject a missing, trusted or exhausted row first. For an
eligible row below MAX_REVISION, increment revision, set trusted=1 and
return True. At the maximum, mark the row exhausted and return False.

For reserve, trust must equal (requested_revision, 1, 0). A matching
replay key in any stored state counts as a duplicate. Both capacity
checks count only RESERVED and RECOVERY rows. The global check precedes
the peer check, including when both limits have been reached.

For integrity, run the foreign key check only after integrity_check
returns exactly [("ok",)]. Success requires zero foreign key check rows.
Diagnostic admission remains a separate design decision.

## Review boundary

The tuple convention is a proposed managed API decision.
Catalog semantic approval and exact internal signatures remain pending.
B3 remains open. Implementation requires separate authorization.
