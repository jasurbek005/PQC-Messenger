#!/usr/bin/env bash
# Build from committed files only. Never include the Android tree or .env.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
out=$(mktemp -d "$HOME/PQC-13E-XXXXXX")
git archive --format=tar.gz --output="$out/pqc-server.tar.gz" HEAD -- \
  mobile/android-lan/pqc_lan.py mobile/android-lan/pqc_net.py \
  server/phase13/{Caddyfile,Dockerfile,Dockerfile.dockerignore,compose.yaml,deploy.sh,init.sh,relay.py,ubuntu.sh,backup.sh,README-UZ.md}
cd "$out"
sha256sum pqc-server.tar.gz > SHA256SUMS
printf 'Server uchun arxiv tayyor. Papka %s\n' "$out"
