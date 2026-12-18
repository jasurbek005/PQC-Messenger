#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
unset DOMAIN DB_PASSWORD ADMIN_PASSWORD ACCESS
dir=/var/backups/pqc13
install -d -m 0700 "$dir"
exec 8>"$dir/backup.lock"
flock -w 90 8
temp=$(mktemp "$dir/.pending.XXXXXXXX")
trap 'rm -f -- "$temp"' EXIT
docker compose --env-file .env exec -T db pg_dump -U postgres -d pqc -Fc > "$temp"
[[ -s "$temp" ]]
mv "$temp" "$dir/pqc-$(date -u +%Y%m%dT%H%M%SZ)-${temp##*.}.dump"
find "$dir" -maxdepth 1 -type f -name 'pqc-*.dump' -mtime +6 -delete
