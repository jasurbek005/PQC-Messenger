# PQCM Media v1 — C3-C transport contract

Baseline 7f081c3. Frozen for local C4 implementation and interoperability tests.
This is an experimental specification. No endpoint, key provisioning, database
migration, permission, client network access or deployment is enabled here.
C2 defines the attachment cryptography. C3-B owns local verification and trust.
This document supersedes C1 where the draft left a choice.

## Wire format

One HTTPS POST /functions/v1/pqc-media/v1 per operation. No query, redirects,
cookies, Origin, content encoding, multipart, range or URL credentials.
Use application/octet-stream, Cache-Control: no-store on both sides.
Authorization is Bearer followed by one space and the existing 64 lowercase hex
group token. Reject duplicate credentials. Verify SHA-256 of its ASCII bytes
against the configured group digest. No service role, database URI or reader
hash belongs in Android config. Do not log bodies, headers, URLs with secrets,
SQL parameters, tokens, hashes, plaintext metadata or raw exceptions.

All integers unsigned big endian. Bytes are raw unless marked ASCII. Reject
unknown versions, opcodes, lengths, extras, trailing bytes and truncation.
Cap the entire request and response at 143360 bytes during streaming, even
without Content-Length. Reject oversized declarations before buffering.
Enforce a 15 s body deadline, 30 s client deadline and two in-flight requests
per client max, one per transfer. Never hold database locks across network IO.

Request = ASCII PQMT | u8 version=1 | u8 op | reader[32] | peerWriter[32] |
id[32] | body. Header 102 bytes. All operations address a single contact pair.
Both credentials are mandatory, including for inbox operations. The actor
presents its own reader and its peer's writer. This tightens the C1 receiver
rule and allows pair-specific polling without revealing a contact list.

- MailStore own[0:32] is the reader, peer[0:32] the remote writer (end exclusive).
  Match lower hex SHA-256 of each raw value to pqc13.boxes.reader and .writer
  respectively. Existing WSS registration sends a raw reader and an ALREADY
  hashed writer. Never hash that registration digest twice. Never transmit
  own[64:96] or peer[32:64] payload secrets. No registration in the media API.
- Resolve actor A and peer B server-side. Reject missing or identical boxes.
  For S operations route = A to B. For R operations route = B to A.
  Every lookup, write, uniqueness constraint and poll is scoped to the resolved
  ordered route and ID. No client-provided box name is authoritative.
- Success HTTP 200 = ASCII PQMR | u8 1 | u8 echoed op | echoed id[32] | result.
  Empty result means exactly the 38-byte header. Match op and ID before use.
  LIST and DISCOVER use all-zero id. All other IDs are nonzero random 32 bytes.
  Generate another before use if zero. No response echoes credentials.
- Errors have empty body. 400 malformed, 401 invalid group, 404 unknown or
  unauthorized route/object, 405 wrong method, 409 state or byte conflict,
  410 expired known object, 413 too large, 415 media type, 429 quota/rate,
  503 unavailable. Indistinguishable 404 for cross-route object access.
  Retry timeouts, 429 and 5xx with identical bytes and full jitter exponential
  delay 1..60 s, respecting Retry-After seconds and fixed expiry. Stop after
  six attempts per foreground run. Never retry by resealing or extending TTL.

## Operations (decimal codes)

T = transfer ID, Q = challenge ID. "-" means zero bytes. u16 length prefixes
are used only where shown. Times are UTC Unix seconds u64. The fixed public
limits are M=2097152, C=131072, N=16. m is 66..444 bytes of C2 sealed manifest.
n is ceil(size/C), 1..16. proof is exactly 82 C2 ciphertext bytes.

| op | role | id | request body | result |
|---|---|---|---|---|
| 1 CHALLENGE | S | Q | expiry:u64, tag[32] | - |
| 2 DISCOVER | R | zero | - | count:u8 (0 or 1), then Q[32], expiry:u64, tag[32] if present |
| 3 REPLY | R | Q | tag[32] | - |
| 4 POLL | S | Q | - | present:u8 (0 or 1), then reply tag[32] if present |
| 10 RESERVE | S | T | Q[32], size:u32, n:u16, mlen:u16, m | status |
| 11 PUT | S | T | index:u16, sealed chunk | status |
| 12 COMMIT | S | T | - | status |
| 13 STATUS | S | T | - | status |
| 14 LIST | R | zero | - | count:u8 (0..2), followed by count records |
| 15 GET | R | T | index:u16 | index:u16, sealed chunk |
| 16 COMPLETE | R | T | proof[82] | - |
| 17 REJECT | R | T | - | - |
| 18 CANCEL | S | T | - | status |

LIST record = T[32], expires:u64, size:u32, n:u16, mlen:u16, m.
Only COMMITTED, in ascending (expires,T) order. No pagination at two active
per destination. Verify the manifest under the current contact and compare
size and count before consent. Never auto-download, preview or export.
status = state:u8, deadline:u64, mask:u16, followed by proof[82] ONLY for
COMPLETE. States 1 RESERVED, 2 UPLOADING, 3 COMMITTED, 4 COMPLETE, 5 REJECTED,
6 CANCELLED, 7 EXPIRED. Bit i = 1 << i means chunk i exists. No bit >= n.
RESERVED mask 0, UPLOADING nonzero, COMMITTED all n bits, terminal mask 0.
Deadline is active expiry or terminal deletion time. A proof from any status
must pass MediaTransfers.confirm before local delivery. Never present server
state, rejection, cancellation or expiration as authenticated peer delivery.

## Opt-in and route binding

Both parties must explicitly opt in and hold a current confirmed pin.
The following control messages expose only fixed protocol constants, random Q,
time and authentication tags. C1's proposed encrypted capability controls are
replaced by MACs for this public transcript. No filenames, fingerprints or
payload secrets appear as clear control fields. This choice needs review before
deployment. No new attachment AEAD nonce is consumed for negotiation.

For original S and R let Sfp,Rfp be raw 32-byte confirmed fingerprints.
Sw,Rw are SHA-256 of each participant's raw writer (own[32:64] or peer[0:32]).
Kf = sender peer[32:64] = recipient own[64:96], Kr the reverse payload root.
Both clients compute the same original order, including on the reply.
Let H = ASCII "PQCM/media/support/1" || Sfp || Rfp || Sw || Rw || Q ||
u64(expiry) || u32(M) || u32(C) || u16(N). Labels are exact ASCII.
Derive each 32-byte key by RFC5869 HKDF-SHA256 with salt Q, IKM Kf or Kr,
info H || "/challenge" or H || "/reply" respectively.
challenge tag = HMAC-SHA256(challenge key, H || "/challenge").
reply tag = HMAC-SHA256(reply key, H || "/reply" || challenge tag).
Compare full tags in constant time. The relay stores opaque tags and cannot
validate end-to-end support. Never trust its flag alone.

Use a fresh Q, expiry = sender now + 600. Require now < expiry <= now + 600
at admission and on first verification. Keep at most one outstanding challenge
per ordered pair. Persist exact pending bytes with pin, challenge and creation
time before sending. Reject unsolicited, wrong route, mismatched, stale or
consumed replies. DISCOVER returns the unexpired pending challenge only.
Reply only after opt-in, pin and tag verification. POLL retrieves the fixed reply
until challenge expiry. An accepted grant expires at expiry + 604200 seconds
(7 days from nominal creation), never refreshed by retries. Keep answered Q
and both tags until grant expiry. Server requires matching answered Q to admit
a new transfer. Existing records retry by T even if grant subsequently expires.
On block, deletion, revision change, opt-out or incompatible version invalidate
local grants and pending challenge, stop requests and require fresh negotiation.
Never send negotiation through text. Accepting a grant never implies consent
to an individual file. Cap challenge starts to 8 per destination per UTC day
and 256 globally per UTC day. Keep expired unanswered Q tombstones for 7 days.
A replayed older challenge cannot refresh a grant or replace a live one.

## Transaction rules

Use a private schema, no Data API, no public bucket. Revoke public, anon and
authenticated access. Require RLS and a dedicated least-privilege backend role,
read-only access to the necessary legacy authorization fields, parameterized
SQL and a fixed search path. No writes to old mail data. Review function gateway
auth in staging. Never relax the existing relay's checks or expose admin keys.

Serialize pilot mutations with one transaction-scoped media advisory lock
including cleanup. Then resolve route, sample DB time after lock acquisition,
expire due rows, check ownership and prior immutable results, enforce quota,
mutate and commit before responding. Do not hold the lock while receiving a
body. Accept 1..M clear bytes. Reserve at most 2 active files / 4 MiB per
destination, 8 / 16 MiB globally. Count successful new reservations only,
8 per destination per UTC day. Reserve terminal slots at admission, counting
active plus unexpired terminal rows, 256/destination and 2048 globally.
Separate rate counters for all attempts including invalid/repeated requests.
Initial staging ceilings per UTC minute: 600 global, 180 per trusted source
IP, 120 per actor reader and 120 per destination writer. Hash keys, bound
counter cardinality, expire after two windows. Unknown IP shares a single
limit. Do not trust arbitrary forwarding headers. Load test before deployment.

- RESERVE is immutable. Store digest of exact reserve body including Q.
  Same scoped T and body returns current status without double charging.
  Different body conflicts. Fixed active expiry = reservation + 86400.
- PUT accepts zero-based i < n, exact min(C,size-i*C)+16 sealed bytes.
  Store bytes and digest. Identical duplicate succeeds even after COMMIT
  while retained. Different duplicate conflicts. No new chunks after commit.
  COMMIT requires complete mask and exact lengths. Repeated COMMIT returns
  current committed or complete status. GET requires COMMITTED.
- COMPLETE requires COMMITTED and exactly one immutable proof. Same proof retry
  succeeds. Conflicting proof fails. REJECT only from COMMITTED. CANCEL only
  from active states. Matching terminal retries are idempotent. Other terminal
  transitions conflict. Server cannot retract downloaded bytes.
- At now >= expiry, EXPIRED wins over any new transition. Release bytes and
  active slot exactly once. All terminal transitions erase chunks and manifest,
  retain scoped T, immutable reserve digest, state, times and any proof for
  604800 seconds from terminal time (expiry for EXPIRED). Purge at deadline.
  STATUS and matching reservation retries can report EXPIRED while retained.
  Expiry-sensitive mutations and GET return 410. Unknown after purge is 404.
  No promise of permanent server replay prevention. Client tombstones remain.
- Lost response: use STATUS and exact saved ciphertext. COMPLETE retry uses
  the persisted proof. On ambiguous proof reservation do not reseal. A new
  attachment needs a new T. Resume only after current pin and local metadata
  checks. Cap active network work separately from the local journal.

## Acceptance before live use

The companion Python tests cover a reference model only. C4 must exercise real
HTTP framing, SQL rollback/concurrency, auth isolation, duplicate headers,
bounded streaming, grant replay, malicious inputs, cleanup, quotas and legacy
text regression. Implement client-side grant persistence and pending-ID discovery.
C3-B still lacks the nonzero-ID generator guard and authenticated pre-consent
manifest inspection API. Add both before wiring requests. Verify independent
Android and server implementations against fixtures. Measure usage on an
isolated staging project and require explicit approval for live changes.

### Synthetic interoperability vector

Each of the following hex bytes repeats 32 times: Sfp=01, Rfp=02, original
raw S writer=0b, raw R writer=0c, Q=04, Kf=06, Kr=07. Expiry=600 (test
clock only). Use the fixed M,C,N above. Independently reproduced with
Python hmac and Node crypto.hkdfSync/createHmac.

    challenge 584d48751374742b47ed53db17d41efa5e5311c991b1d975b56d0284b8032242
    reply     5dabd12c221b0433e4e5dfbfef7c9c4bf99faae330df8f72ade65b05d882c728

Run python3 tools/media_v1/test_contract.py from the repository root.
The model assumes a valid grant for file operations and one destination for
accounting. It does not enforce group login, HTTP policy or global quotas.
