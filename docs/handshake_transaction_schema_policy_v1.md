# Managed transaction schema verification policy v1

Status: PROPOSED
Stage: IP-003-B
Scope: Linux host research
Baseline: 9141c4ddb6130083eb4643dd858379b694c6765d

## Reference schema

The reference is SCHEMA in tests/handshake/integrated_store_v1.py
at the baseline above. The managed path uses three fixed internal
statements for trust, replay and replay_peer_state.

Preserve column order, declared types, nullability, defaults, primary
keys and STRICT status. In particular, reserve currently inserts into
replay by column position.

Preserve every CHECK, including byte lengths, revision bounds, flag
and role domains, allowed replay states, exhausted=0 OR trusted=0,
and local_identity != peer. Preserve replay.peer REFERENCES trust(peer),
UNIQUE(role,local_identity,peer,handshake_id), and the nonunique
replay_peer_state index with key columns (peer,state) in that order.

## Admission and decision

Use the authorized managed connection to an existing database file.
Acquire a managed write transaction before inspecting or creating the
main schema. Perform classification, creation if needed, and final
verification on that same connection in the same transaction.

Empty means main contains no application-defined schema objects.
For an empty schema, create all three reference objects using fixed
individual statements, verify the complete result, then commit.

For an existing complete match, verify and finish without issuing DDL.
Reject a partial schema, unexpected application tables, views, triggers
or indexes, or a mismatch in any required object. Record the object
and mismatch category. Do not fill missing pieces or migrate in place.

## Verification rule

Compare main.sqlite_schema object inventory and stored definitions
against a trusted reference generated from the pinned DDL with the
same SQLite runtime. Compare application object definitions exactly.
Treat differences, even potentially equivalent rewrites, as requiring
review. Do not execute stored schema text as verification input.

Also compare table, column, foreign-key and index metadata against the
reference. Include index uniqueness, origin, key order, collation and
sort direction. Identify constraint-generated indexes by their table,
origin and key metadata. Verify CHECK expressions through the stored
table definitions. Record which comparison failed.

## Connection and journal configuration

Preserve the B2 open checks for foreign_keys=1 and synchronous=2.
The supported research journal modes are DELETE and WAL. Select the
requested mode only under separate configuration authorization outside
an active transaction, then read back the effective mode. A mismatch
blocks schema admission. Schema verification itself does not change
journal mode.

## Completion and evidence

Publish success only after schema verification and verified transaction
completion. On failure, preserve the primary error and any cleanup
error. An uncertain completion retains the bound resource and failure
evidence under the transaction contract.

IP-004 should exercise empty, matching, partial and mismatched schemas
in both DELETE and WAL. Include a removed CHECK, reordered replay
columns, a missing foreign key, wrong index order, an extra trigger,
and a failure between the first and second CREATE. For that last case,
verify that a confirmed rollback leaves no partial application schema.

This policy is a design proposal. B3 remains open.
