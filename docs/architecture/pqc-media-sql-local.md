# C4-A — local PostgreSQL candidate (68921d1)

Run bash tools/media_v1/check_pg.sh as an ordinary user with PostgreSQL 15+
server tools on PATH or in /usr/lib/postgresql/*/bin. The script creates a
temporary cluster under a mode-0700 directory, with no TCP listener and no
connection to Supabase. It creates synthetic roles and two legacy fixture
tables and removes the cluster on exit. Never run test_pg.sql on existing data.
The parallel check races two independent psql sessions against one remaining
slot. Expect one 200 and one 429. Also run python3 -B tools/media_v1/test_contract.py.

The candidate stays outside supabase/migrations. Do not push it, put the
schema in Data API, add public policies, or call from Android. C4-A tests run
as the disposable owner. SECURITY INVOKER and deny-by-default ACL/RLS are
intentional. No production runtime role has been granted access. The SQL
does not configure a hosted endpoint or any real credentials.

C4-B adapter requirements:
- Bind all parameters. For each request validate raw header, method, version,
  lengths, content type, deadlines, group token and capability shapes per C3-C.
  Compute g as lower hex SHA-256 of ASCII group token, r and w as lower hex
  SHA-256 of raw reader and peer writer. Never accept externally supplied
  digests. The SQL interface trusts its caller to perform that conversion.
  Treat digests as credentials. Never log query parameters.
- Execute one SELECT pqcm14.request(g,r,w,op,k,p) per READ COMMITTED
  transaction. k and p are binary ID and operation payload. Commit before
  returning the response, including handled errors so cleanup persists.
  Database JSON is internal. Decode hex and serialize the exact C3-C binary
  response, omitting nullable fields where required. No raw SQL errors.
- This pilot uses one advisory transaction lock for media state and bounded
  counts from retained records. Chunk retries compare the full stored bytes
  directly. No redundant chunk digest column. A recipient proof is opaque
  until the Android sender validates it. The server checks only its length.
- Before staging, implement rate accounting for all attempts (rate table
  reserved only), scheduled sweep during inactivity, and a reviewed restricted
  execution role with least privilege and appropriate RLS. Keep credentials
  and owner-only access out of the client. Validate hosted default grants,
  privileges, timeouts, resource budgets and end-to-end auth isolation.
  This candidate is incomplete for production. No legacy data writes.
