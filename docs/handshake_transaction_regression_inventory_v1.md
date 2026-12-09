# Managed transaction permanent regression inventory v1

Status: PROPOSED
Stage: IP-004
Scope: Linux host research
Baseline: 9141c4ddb6130083eb4643dd858379b694c6765d

## Execution and evidence

The IDs below identify test requirements. One ID may require multiple
parameterized cases. Run database-backed cases on separate temporary
databases in DELETE and WAL modes and record the effective mode.
Use the managed entry points under test. Use a fresh independent
connection after completion to observe durable state. Record runtime,
case ID, mode and outcome. Report the historical suite separately.

## Lifecycle and ownership

| ID | Scenario | Required observation |
|---|---|---|
| TR-001 | Begin READ and WRITE on an authorized open connection | Correct immutable mode and ACTIVE state. No SQLite transaction effect before resource admission. |
| TR-002 | Direct construction, closed parent, invalid owner or wrong parent | Admission fails before SQLite effects. Existing owner records and tokens retain their original bindings. |
| TR-003 | Compare lifecycle behavior with all 13 transitions in the pinned lifecycle design | Exercise every allowed edge and reject disallowed operations from each state. Terminal resources remain single-use. |
| TR-004 | Attempt a second begin, reentrant operation or parent close during an active or transitional transaction | Conflict is rejected. The original transaction retains its binding and can complete normally when eligible. |
| TR-005 | Use from another thread or an inherited process context | Reject before acquiring an inherited resource mutex or touching SQLite. Parent remains usable in supported fork conditions. |
| TR-006 | Complete by verified commit and by verified rollback | Observe the corresponding terminal state, restored required configuration and retirement of the child token exactly once. Parent remains usable. |
| TR-007 | Invalidate normal admission while authorized rollback is still eligible | Cleanup can complete under its own authority. Normal work remains blocked. |
| TR-008 | Raise during completion before or after a possible SQLite effect | An exception alone proves neither commit nor rollback. If the outcome cannot be verified, retain the resource, block conflicting work and perform no automatic retry. |
| TR-009 | Fail required cleanup or retirement after a primary failure | Preserve both failures, retain unresolved bindings and withhold successful retirement. |

## Operations and observable data

| ID | Scenario | Required observation |
|---|---|---|
| TR-010 | Dispatch each catalog ID, an unknown ID, a wrong-mode write and OP-008 through read/write | Only approved combinations execute. Diagnostic dispatch through read/write and unknown IDs fail before statement execution. No raw cursor or connection escapes. |
| TR-011 | Vary tuple type and arity, peer type and length, context type and revision | Reject invalid arguments before execution. Cover bool, int subclass, zero, MAX_REVISION+1, and both valid revision endpoints. |
| TR-012 | Enroll a new peer, enroll the same peer after revocation, and read an absent peer | First enrollment yields True with snapshot (1,1,0). Repeat yields False and preserves the revoked row. Missing snapshot is None. |
| TR-013 | Revoke and retrust missing, trusted, untrusted and exhausted rows below and at MAX_REVISION | Check result and full stored tuple independently. From (MAX_REVISION,0,0), revoke yields True and retrust yields False in separate cases. Each sets exhausted on commit and preserves the starting tuple on rollback. |
| TR-014 | Reserve with overlapping trust, duplicate and capacity failures | Preserve precedence UNTRUSTED, DUPLICATE, GLOBAL_LIMIT, PEER_LIMIT, then RESERVED. Duplicate detection covers every stored state. Exercise global counts 63/64 and peer counts 1/2 with the other limit isolated. |
| TR-015 | Read replay state and pending count across RESERVED, RECOVERY, CONSUMED, ABORTED and absent keys | Return the stored state or None. Count only RESERVED and RECOVERY across all peers. |
| TR-016 | Write then read on the same WRITE transaction, followed separately by commit and rollback | The in-transaction read sees the provisional write. A fresh observer after completion sees it only in the commit case. |
| TR-017 | Exercise the existing fixture diagnostic contract | True requires exactly the successful integrity result and no foreign-key violations. A failed first check short-circuits the second. Managed diagnostic authorization remains a separate decision. |

## Schema and configuration

| ID | Scenario | Required observation |
|---|---|---|
| TR-018 | Initialize an existing file with empty application schema | Create both STRICT tables and the named index in one transaction. Verify definitions and metadata before publishing success. |
| TR-019 | Open a matching populated baseline schema | Accept without DDL. Preserve existing trust and replay rows and verify them after completion. |
| TR-020 | Present a partial schema or change a CHECK, column order, foreign key, UNIQUE constraint, STRICT setting or index key order | Reject each variant. Record the mismatch and preserve the original schema and data. |
| TR-021 | Add an unexpected application table, view, trigger or index, or supply a differently written stored definition | Reject under the proposed exact-match policy. No automatic repair. |
| TR-022 | Fail after the first CREATE and before the second, then verify rollback | A fresh observer finds no partial application schema. If completion is uncertain, apply TR-008. |
| TR-023 | Request DELETE and WAL separately, including an effective-mode mismatch | Verify mode outside the active transaction. Mismatch blocks admission. Schema work does not change journal mode. Preserve B2 foreign_keys=1 and synchronous=2 checks. |

## Review boundary

Before implementation, map these requirements to existing coverage and
identify the new permanent test methods and their target files.
Historical regression: 1337/1337 PASS as previously reported.
Current inventory execution: pending.
Exact internal signatures, implementation file scope and rollback
policy remain subject to readiness review. B3 remains open.
