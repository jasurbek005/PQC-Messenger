# 14-C4-B local adapter (617a3a4)

Run bash tools/media_v1/check_edge.sh with Node 24, TypeScript 6 and local
PostgreSQL tools. No npm install, Supabase link, Deno server, Docker, network
credentials or live project needed. The C4-A disposable cluster is reused for
the duration of this test only. Two new synthetic mailboxes and fixture group
digest are installed AFTER the C4-A checks. The SQL rate test rolls back its
counters. Repeat if its fixed UTC minute changes during the burst.

The test runner runs the C3-C model, local SQL suite, competing reservations,
ACL checks, rate windows, Fetch unit tests and one Fetch-to-psql round trip.
Fixtures use explicit test bytes and synthetic opaque proofs. The psql bridge
is test-only. No driver, TLS, HTTP socket, real phone or hosted gateway is
exercised by this test. Never point the fixture runner at an existing cluster.

The candidate is outside supabase/functions and supabase/migrations.
handler.ts implements bounded binary framing and result translation. The
Deno entry uses the same pinned postgres package as the relay, with bound
parameters and two separate autocommit operations. Only trusted server code
may supply digests. A trusted runtime must call admit before dispatch. Role
pqcm14_edge is NOLOGIN and receives only schema usage and execution of those
two routines. No credentials, login membership or owner URL are provisioned.
The SQL wrappers are SECURITY DEFINER with fixed search_path and explicit
schema names. In the disposable cluster they run as fixture owner. Before
staging, review a restricted non-superuser function owner, explicit grants and
RLS, migration ownership, error scrubbing, connection pooling and TLS settings.
The Edge role can bypass the first throttle by calling dispatch directly, so
its credentials are a server trust boundary. Never expose SQL RPCs to clients.

Global/source counters run before parsing. All callers share the unknown
source bucket until reliable proxy attribution is reviewed. Credential
counters apply to validly framed requests with valid group and registered
credentials, including unauthorized routes and conflicts. Invalid frames are
charged to global/source only. This is a deliberate clarification of C3-C.
No forwarded IP headers are trusted. SQL state cleanup is still request-driven.
C4-C must cover scheduled cleanup, raw duplicate headers before normalization,
gateway path and JWT settings, abuse controls and resource measurements.
There is no automatic deployment, server config change or Android integration.
