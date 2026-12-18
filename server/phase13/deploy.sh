#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ ! -f .env ]]; then
  domain=${1:-}
  [[ ${#domain} -le 128 && $domain =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]] || {
    echo 'Domenni kiriting. Masalan bash deploy.sh chat.example.org' >&2
    exit 1
  }
  python3 - "$domain" <<'PY'
import sys, secrets
with open(".env","x") as out:
    print("DOMAIN="+sys.argv[1],file=out)
    for k in ("ADMIN_PASSWORD","DB_PASSWORD"):
        print(k+"="+secrets.token_hex(32),file=out)
    print("ACCESS=13feed00"+secrets.token_hex(28),file=out)
PY
fi
unset DOMAIN DB_PASSWORD ADMIN_PASSWORD ACCESS
docker compose --env-file .env up -d --build
echo 'Birinchi telefonga kiritiladigan maxfiy kod. Uni ommaga tarqatmang.'
awk -F= '/^DOMAIN=/{d=$2} /^ACCESS=/{a=$2} END{print "PQCN1|" d "|" a}' .env
