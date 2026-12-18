# C4-C local security and maintenance review

Based on 2e84c8e, including the TypeScript compilation workaround.
Run bash tools/media_v1/check_edge.sh with the C4-B toolchain. Test only on
synthetic data. The harness creates a private ephemeral cluster, enables the
two legacy fixture RLS flags, then installs 003 in one transaction. The
existing application, migrations, config and public API are unchanged.
The test harness does not install 004 or require pg_cron.

## Roles and cleanup

The non-login worker owns the three fixed-search-path definer functions.
Its explicit grants allow two read-only legacy lookups and only required
media operations. New policies permit those lookups in the RLS-enabled
fixture. No grant of worker membership to an application login is allowed.
The edge role keeps only admit and dispatch. The timer role may call only
maintenance. A compromised adapter can still misuse credentials or skip
admit. Raw HTTP parsing, source attribution, secret management, a real
postgres.js driver run and TLS remain separate staging gates.

maintenance calls the same serialized sweep used by requests. Tests invoke it
twice without traffic and check old payload removal, terminal retention, full
purge and preservation of a fresh chunk. Deletion is logical. It does not
guarantee physical reclamation, secure erase or removal from backups.

004 is a disabled-by-default candidate for a separately approved staging
project. Never include it in the automatic migration path. It assumes pg_cron
is installed, a dedicated limited login with inherited timer privileges and
cron access, and explicit per-transaction opt-in. The custom setting is an
accident guard, not an authorization control. The optional job runs every
five minutes. Neither its execution nor hosted role creation has been tested.
Before rollout verify membership, owner transfer permissions, ACLs, pg_cron
job identity, successful job_run_details over at least two idle periods,
retention, contention and a tested unschedule plan for this job alone.
A paused project or failed scheduler can delay deletion.

## Capacity model

Reference snapshot 2026-12-18: Free 500 MB database, 5 GB uncached egress,
500,000 Edge invocations. Check current usage across the organization and
project before making decisions. No dashboard was queried. Run:

    python3 tools/media_v1/budget.py
    python3 tools/media_v1/budget.py --daily 8 --clients 2 --poll 10

Assume 30 days, 8 successful 2 MiB files per day total and two routes each
polling one LIST per minute around the clock. Budget one additional LIST per
transfer. One full delivery uses 37 calls including those foreground LISTs.
This estimates 95,280 invocations, 0.503 GB of downloaded ciphertext chunks.
Ten-second idle polling alone uses 518,400 calls. Prefer foreground-only
polling with backoff. No automatic polling is implemented in this patch.
Active payload reservation is 16 MiB globally. That is a logical clear-byte
cap, not physical database size. Include indexes, TOAST, WAL, bloat, other
project traffic, cron logs, failed calls and retries in staging measurements.
No assurance of free operation or storage fit follows from this model.

References:
https://supabase.com/pricing
https://supabase.com/docs/guides/functions/pricing
https://supabase.com/docs/guides/cron/quickstart
https://www.postgresql.org/docs/current/sql-createfunction.html
