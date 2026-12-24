#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bin=$(pg_config --bindir 2>/dev/null || true)
if [[ ! -x "$bin/initdb" ]]; then
    bin=$(find /usr/lib/postgresql -name initdb -type f 2>/dev/null | sort -V | tail -1 || true)
    bin=${bin%/initdb}
fi
if [[ ! -x "$bin/initdb" || ! -x "$bin/psql" || ! -x "$bin/pg_ctl" || $EUID == 0 ]]; then
    echo "SQL | SKIPPED | local PostgreSQL tools and non-root user required"
    exit 0
fi
umask 077
tmp=$(mktemp -d /tmp/pqc-c2.XXXXXXXX)
trap 'if [[ -e "$tmp/db/postmaster.pid" ]]; then "$bin/pg_ctl" -D "$tmp/db" -m fast -w stop >/dev/null || exit 1; fi; rm -rf -- "$tmp"' EXIT
"$bin/initdb" -D "$tmp/db" -U postgres -A trust --no-locale -E UTF8 >/dev/null
"$bin/pg_ctl" -D "$tmp/db" -o "-c listen_addresses='' -k $tmp -p 55432" -l "$tmp/log" -w start
env -i PATH="$PATH" "$bin/psql" -X -h "$tmp" -p 55432 -U postgres -d postgres -q -v ON_ERROR_STOP=1 -f smoke.sql
echo "V2 SQL LOCAL | PASS | ROLLED BACK"
