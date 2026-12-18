#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
unset PGHOST PGHOSTADDR PGPORT PGSERVICE PGSERVICEFILE PGPASSFILE PGUSER PGDATABASE PGPASSWORD PGOPTIONS PGCLUSTER
if [[ $(id -u) == 0 ]]; then echo "Use an ordinary user"; exit 1; fi
if ! command -v initdb >/dev/null; then
  for dir in /usr/lib/postgresql/*/bin; do
    if [[ -x "$dir/initdb" ]]; then export PATH="$dir:$PATH"; fi
  done
fi
for cmd in initdb pg_ctl psql; do
 command -v "$cmd" >/dev/null || { echo "Missing $cmd. Local PostgreSQL 15+ required."; exit 2; }
done
base=$(mktemp -d /tmp/pqcm14.XXXXXXXX)
cleanup() {
 if [[ -f "$base/db/postmaster.pid" ]]; then
   pg_ctl -D "$base/db" -m fast -w stop >/dev/null || return 1
 fi
 rm -rf -- "$base"
}
trap cleanup EXIT
initdb -D "$base/db" -U fixture --auth-local=trust --auth-host=reject --no-locale -E UTF8 >/dev/null
pg_ctl -D "$base/db" -l "$base/log" -o "-c listen_addresses='' -c pqcm14.fixture=disposable -k $base" -w start >/dev/null || { cat "$base/log"; exit 1; }
sql() { psql -X -h "$base" -U fixture -d postgres -v ON_ERROR_STOP=1 "$@"; }
sql -f tools/media_v1/test_pg.sql
# Two sessions race for the last active slot. Each must commit independently.
for n in 8 9; do
 sql -Atqc "select check_request(10,$n,reserve_body())->>'code'" > "$base/$n" &
 if [[ $n == 8 ]]; then first=$!; else second=$!; fi
done
wait "$first"; wait "$second"
diff -u <(printf '200\n429\n') <(sort "$base/8" "$base/9")
echo 'Parallel quota test PASS'
echo '14-C4-A LOCAL POSTGRESQL TESTS PASS'
sql -f tools/media_v1/test_edge.sql
echo 'Restricted role and SQL rate checks PASS'
sql -f tools/media_v1/test_harden.sql
echo "14-C4-C ROLE AND MAINTENANCE TESTS PASS"
echo "=== COMPILE TYPESCRIPT TO JAVASCRIPT ==="

tsc --strict \
    --target es2022 \
    --module esnext \
    --lib es2022,dom \
    --outDir "$base" \
    supabase/media-local/edge/handler.ts

mv "$base/handler.js" "$base/handler.mjs"

sed 's|../../supabase/media-local/edge/handler\.ts|./handler.mjs|g' \
    tools/media_v1/edge.test.mjs \
    > "$base/edge.test.mjs"

grep -Fq './handler.mjs' "$base/edge.test.mjs"

echo "TYPESCRIPT COMPILATION: PASS"

echo "=== EXECUTE EDGE TESTS ==="

PQCM_FIXTURE_SOCKET="$base" node --test "$base/edge.test.mjs"
echo '14-C4-B LOCAL FETCH AND POSTGRESQL TESTS PASS'
echo '14-C4-C LOCAL REGRESSION PASS'
