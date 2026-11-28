# SQLite Atomic Activation Crash Injection

## 1. Metadata

- Project: PQC Messenger
- Development day: 21
- Related decision: ADR-HS-002
- Status: Research prototype validation
- Production approval: Not granted

## 2. Purpose

Exercise actual SQLite transactions
rather than symbolic persistence flags.

Validate transaction rollback and
recovery after process termination.

## 3. Experimental storage

The test suite uses temporary SQLite
database files on the development host.

The schema is experimental.

It is not the production Room schema.

Traffic key records and M4 messages
contain public synthetic placeholders.

No real secret is persisted.

## 4. Transaction configuration

Test both DELETE and WAL journal modes.

Use synchronous FULL.

Enable foreign key enforcement.

Use BEGIN IMMEDIATE for installation.

Create installation records without
overwrite or replacement semantics.

## 5. Durable intent

Prepare a persistent installation intent
and replay reservation before activation.

The intent does not authorize traffic.

The intent and reservation must be
consistent before installation begins.

## 6. Activation transaction

The transaction includes:

- Session metadata.
- Synthetic wrapped key record.
- Outgoing counter initialization.
- Incoming replay initialization.
- Responder completion record.
- Handshake replay consumption.
- Committed installation intent.

Incoming unused state is represented
by SQL NULL in this experimental schema.

The first valid incoming counter may
therefore be zero.

This representation is not yet approved
as the production Room schema.

## 7. Failure injection checkpoints

CP-01: After transaction entry.

CP-02: After session insertion.

CP-03: After key record insertion.

CP-04: After outgoing counter insertion.

CP-05: After incoming state insertion.

CP-06: After completion record stage.

CP-07: After replay consumption.

CP-08: After committed intent update.

CP-09: After successful COMMIT return.

For initiator CP-06, no responder
completion record is inserted.

## 8. Exception injection

Inject an exception at each checkpoint.

Roll back an active transaction.

Reopen the database.

Verify absence or complete installation
according to the checkpoint.

An exception after COMMIT must not
be treated as proof of rollback.

## 9. Process termination injection

Run installation in a separate process.

Terminate that process using SIGKILL
at the selected checkpoint.

Confirm actual process termination.

Reopen the database from the parent.

Verify database consistency and
installation state.

This tests host process termination,
not physical device power loss.

## 10. Recovery checks

Use a consistent read transaction.

Check the expected session binding.

Check all required installation records.

Check replay and intent state.

Require current policy authorization.

Reject missing and conflicting records.

The test assumes the previous writer
has terminated before reconciliation.

## 11. Confirmed absence

Require absence of installation records.

Require a pending installation intent
and reserved handshake replay record.

Persist the abort disposition atomically.

Retain the aborted replay tombstone.

Reject subsequent installation attempts.

## 12. Counter preservation

Advance actual stored counter values.

Close and reopen the database.

Attempt duplicate installation.

Verify that stored counters remain
unchanged.

Recovery must not reinitialize counters.

## 13. Responder M4

The synthetic M4 record is included
in the installation transaction.

Do not return M4 for absent or
inconsistent installation state.

Do not return M4 for initiator sessions.

Apply simulated current trust and
wrapping key availability gates.

## 14. Test matrix

Exception injection:

2 journal modes x 2 roles x 9 points
= 36 scenarios.

Process termination injection:

2 journal modes x 2 roles x 9 points
= 36 scenarios.

Duplicate and counter preservation:

2 journal modes x 2 roles
= 4 scenarios.

Missing and conflicting records:

2 journal modes x 8 mutations
= 16 scenarios.

Current policy:

2 journal modes x 4 combinations
= 8 scenarios.

Total: 100 scenario executions
within five unittest test methods.

## 15. Limitations

No Android Room transaction is tested.

No Android Keystore operation is tested.

Synthetic key record comparison is not
authenticated decryption.

Trust and key availability are flags.

No physical power interruption occurs.

No termination inside the COMMIT
operation itself is injected.

No concurrent writer race is exercised.

No process death during intent creation
or abort disposition is injected.

The M4 read follows reconciliation
outside its read transaction.

Production release requires coordinated
authorization and snapshot ownership.

Cache expiry and retention are not tested.

Database rollback attacks are unresolved.

The schema is not a production migration.

Production approval is not granted.
