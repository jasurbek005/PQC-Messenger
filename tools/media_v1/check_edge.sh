#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
unset PQCM_FIXTURE_SOCKET
node --version
tsc --version
tsc --strict --noEmit --target es2022 --module esnext --lib es2022,dom supabase/media-local/edge/handler.ts
python3 -B tools/media_v1/test_contract.py
bash tools/media_v1/check_pg.sh
