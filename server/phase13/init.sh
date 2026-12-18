#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 -U postgres -d pqc <<'SQL'
\getenv pass DB_PASSWORD
CREATE ROLE relay LOGIN PASSWORD :'pass';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO relay;
SQL
