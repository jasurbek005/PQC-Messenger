# Phase 06 — restart retirement, Room v5

Recovery is lazy. AndroidHandshake.create calls prepare on a worker before
admitting the first handshake in the process. Activity recreation reuses that
process's report and does not invalidate live coordinators. Only the production
singleton owns the file lease. Do not create another owner or delete its lock
file. Another process must wait for process exit before it can acquire it.
Do not invoke sweep directly in application code.

Migration 4 to 5 adds pqcm_sessions and leaves all old tables intact.
It does not infer authority or reconstruct a journal from v4 counter rows.
Those records and stored keys remain untouched. Do not use destructive
migration fallback. An unrecognized journal phase or missing/out-of-range
counter on a nonterminal record blocks new handshake creation.

1. Insert both initial counters and INSTALLING in one Room transaction.
2. Write the protected key file and verify by reading it back.
3. Change INSTALLING to INSTALLED only when both counters remain initial.
   This records local persistence, not peer delivery, trust or activation.
4. Each later counter write must observe INSTALLED in its own transaction.
5. At the next process startup gate, validate the journal, transition
   INSTALLING to ABORTED and INSTALLED to RETIRED in one transaction.
   Terminal rows stay terminal. A crash before commit rolls back both changes.
   A retry after commit does nothing.

A restart requires a fresh signed handshake. No old handle, SID, counter
or key is reused. Interrupted installs in the current process leave evidence
until the next process. The journal does not delete protected files, reclaim
space, validate historical file contents or resist whole-device rollback.
M1 claims remain consumed. Lost M4 delivery is not automatically retried.
This is conservative retirement, not restoration of an active session.

Run python3 -B mobile/android-lan/tests/recovery_sql.py -v from the repository
root to exercise the extracted SQL with Python SQLite. ProcessLeaseTest is
a JVM test. SessionRecoveryTest is a separate device instrumentation test.
