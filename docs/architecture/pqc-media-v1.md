# PQCM Media v1 — Phase 14-C1 architecture
Date: 2026-12-18
Baseline: feature/pqc-messenger-v2-ui @ eba0012
Status: DRAFT / architecture checkpoint only. No runtime code, migration, permission,
dependency, endpoint or deployment change. This is not a validated cryptographic protocol.
Audit SHA-256:
7eb391071ce6a58a34d7a8b930028f01e4d81b9b7d5edaaf560d1baa60e58529

## 1. Purpose and existing boundaries

PQC Messenger already has separate local, LAN and persistent Internet chat paths.
Media v1 is a bounded **Internet attachment pilot** for two upgraded, previously
confirmed contacts: small images and arbitrary user-selected documents. It is not
live audio/video, a public file service, a replacement for the text protocol, or a
production security claim.

Observed from the exported source at the baseline:

| Surface | Observed behavior |
|---|---|
| LanChat.kt | strict UTF-8 text, 1..4096 encoded bytes; text only |
| MailStore.kt | text enqueue/receive bounded to 4096 bytes; 200 local pending messages; 100 retained bodies |
| MailStore.kt | direction-specific mailbox secrets; existing GCM AAD includes sender, receiver and message ID; current(pin) gates access through IdentityVault |
| MailSync.kt | received WSS frame <=4141 bytes; existing ops and receipt semantics |
| pqc-relay/index.ts | mail upload <=4173 bytes; mail WSS lifetime 125 seconds |
| pqc-relay/index.ts | mailbox quota 100 pending, 200/day, 256 boxes total; existing request caps |
| pqc_relay.sql | queue payload hex <=8248 characters; retention seven days |
| Android manifest / Gradle | minSdk 24 / targetSdk 34; existing OkHttp, JCA and Bouncy Castle; no media permission expansion needed for a document picker |

Even ignoring encoding and metadata, a 2 MiB file takes at least 512 existing
4096-byte messages. It would exceed one mailbox's daily quota and displace text
traffic. Base64 makes this worse. Do not change text limits, tunnel file chunks
through text, or reinterpret any existing text message as a file command.

The audit is source evidence, not a live database inventory. Build/unit tests
and the visual smoke test for 14-B4 were reported passing; two-device text and
receipt regression remains pending.

## 2. Decision: separate pilot plane

Text plane: existing MailStore/MailSync, PQCH/PQCM and pqc-relay stay compatible.
Media plane: a new opt-in private HTTPS binary endpoint (proposed function
pqc-media, wire version 1), separate journal and a bounded private server queue.
No upload to public buckets, no external image or file host, no plaintext relay.
Short independently retryable requests instead of depending on an extended WSS
session. Old versions continue to use the text plane only.

The initial server design uses bounded ciphertext chunks in a separate Postgres
schema (bytea, not hex). This is a deliberately small closed-group pilot rather
than a general file-storage solution. Database transactions simplify reservation,
commit, idempotency and cleanup. The storage decision must be revisited for
larger files or video: consider a private ciphertext object store with explicit
authorization, bounded manifests and cleanup, or an authenticated direct
transport. Do not route audio/video calls through the SQL queue.

No project plan upgrade, public bucket, new external paid service, or live
Supabase change is authorized by this document. Before deployment measure the
actual existing project database/egress/invocation use and check current
provider limits. Budget below is an application cap on logical reservations,
not a guarantee of database disk usage or free hosting capacity.

## 3. Proposed pilot budget (review before deployment)

These are product/engineering choices for the first release, not existing quotas.

| Limit | Value |
|---|---:|
| Max clear attachment | 2 MiB (2,097,152 bytes), nonempty |
| Clear chunk size | 128 KiB (131,072 bytes) |
| Max chunks/file | 16 |
| Max sealed data chunk | 131,088 bytes (16-byte tag) |
| Max sealed manifest | 1,024 bytes (canonical codec tighter) |
| Max binary request body | 140 KiB (143,360 bytes), enforced during stream read |
| Concurrent active transfers per destination mailbox | 2 |
| Reserved clear bytes per destination mailbox | 4 MiB |
| Global active reserved clear bytes | 16 MiB |
| Global active file rows | 8 |
| New file reservations per mailbox per UTC day | 8 (count starts, not only completed files) |
| Server upload/download availability | 24 h fixed from reservation, never extended by retry |
| Terminal server tombstones / receipt availability | 7 days from terminal state |
| Terminal row budget | 256 per destination mailbox, 2048 globally; reserve a terminal slot at admission |
| Support challenge expiry | 10 min; confirmed support expires after 7 days |
| Max local unfinished transfers per contact/direction | 2 |
| Local encrypted attachment budget | 32 MiB aggregate, reserve before import |
| Local terminal ID ledger | 4096 per contact/direction, fail closed at cap; no silent replay eviction |

Use one in-flight chunk per transfer and at most two concurrent transfer requests
per handset. Separate media per-IP, per-reader, per-writer and global rate caps
with backoff/jitter and a global hard stop. Exact rate values will be set in the
server load-test phase, not copied from the text endpoint. Account for manifest,
tags, request overhead, index/row overhead, TOAST, WAL and bloat independently of
reserved clear bytes. No claims about actual Supabase quota usage until measured.

## 4. Trust and compatibility

- Only the existing active, confirmed IdentityVault.Pin may authorize local
  operations. Bind every local transfer, control message, journal and decrypted
  view to (contact UUID, local revision, local fingerprint, peer fingerprint).
  Check current pin before starting and before publishing results; do not hold
  vault/database locks over network calls. Revocation cancels work, disallows
  decrypt/export/send, and schedules removal of local attachment records.
- Local UUID and revision are not shared wire identifiers. Use the canonical
  sender and recipient 32-byte fingerprints decoded from the existing 64-hex
  fingerprint format, in sender->recipient order, for wire binding.
- Use the already exchanged direction-specific mail payload secret only as
  input to a domain-separated KDF. The outgoing root is peer[32..63];
  incoming root is own[64..95] (0-based inclusive). Existing mail encryption,
  receipt keys, reader/write capabilities and handshake format are NOT changed.
  The integration should expose narrow operations from MailStore.current,
  not expose full mailbox arrays, raw PQ keys, or mutable pins to UI/Intents.
- A server feature flag alone does not establish peer support. Enable media only
  after opt-in on both new implementations and an authenticated v1 capability
  challenge/reply on the separate media plane. Use a fresh random 32-byte
  challenge ID, mutually bound route, protocol version, fixed limits and
  expiry. Use separate forward/reverse KDF domains for challenge and reply;
  a reply must authenticate the original pending challenge and selected limits.
  Do not accept unsolicited/stale/replayed replies. Freeze exact control
  ciphertext for retries. Keep support cache tied to local pin and expiry;
  disable after block/re-pair/incompatible response. Old clients never see
  these controls in their text history.
- Receiver must explicitly accept an authenticated manifest before downloading
  its chunks. A manifest may be discovered automatically in foreground, but
  never auto-open a document or automatically export it.

Threat scope: untrusted relay, malformed or malicious peer input, cross-contact
substitution, replay, reordering, truncation, duplicates, interrupted I/O,
oversized data, unauthorized mailbox access. Out of scope: compromised sender
or recipient OS/device, arbitrary malicious participant DoS, metadata anonymity,
and recovery of data that an authorized recipient already exported.
Existing long-lived direction secrets do not by themselves provide attachment
forward secrecy or post-compromise security. Do not claim a new PQ security
proof, independent review, or FIPS validation for this proposal.

## 5. Draft encrypted envelope (to freeze in 14-C2)

Use vetted library primitives, not homemade ciphers. Proposed suite:
HKDF-SHA-256 (RFC 5869), AES-256-GCM with 128-bit authentication tag, and
SHA-256 for whole-file integrity after authenticated chunk decryption.

Notation: concat = unambiguous concatenation; all integers unsigned big-endian,
strictly range checked before allocation; use fixed-size raw IDs, not ambiguous
string delimiters. S and R are original sender and recipient fingerprints
respectively (32 bytes each). T is fresh 32 random bytes from SecureRandom;
never reuse T for a newly encoded attachment under the same direction root.
Retries reuse stored exact ciphertext, not a re-encryption of a source URI.

Common context C = ASCII("PQCM/media/1") || S || R || T.
For forward direction root, HKDF-Extract(salt=T, IKM=direction root).
HKDF-Expand(PRK, info=C || ASCII("/manifest"), 32) -> manifest key.
HKDF-Expand(PRK, info=C || ASCII("/chunk"), 32) -> chunk key.
For completion receipt derive key with the reverse direction root,
HKDF-Extract(salt=T, IKM=reverse root) followed by Expand with
C || ASCII("/receipt"), 32. This binds a proof to the reverse direction
without reusing any existing text keys for direct GCM encryption.

Manifest plaintext proposal:
  magic ASCII("PQMF") (4 bytes), version u8 = 1, clear_size u32,
  chunk_count u16, whole_clear_sha256 (32 bytes), mime_len u8, name_len u16,
  mime bytes, filename bytes, no trailing bytes.
  Size 1..2 MiB; count = ceil(size / 131072), range 1..16.
  Filename 1..255 UTF-8 bytes, MIME 1..127 printable ASCII bytes, strict
  decoder, no path semantics, reject controls/NUL. MIME is only a hint.
Manifest AES-GCM nonce = 12 zero bytes under unique manifest key,
AAD = C || ASCII("/manifest"). Exactly one immutable manifest per T.
Store and send tag-appended ciphertext, not manifest plaintext. Max canonical
manifest plaintext is 428 bytes, sealed is 444 bytes.

Data chunk i: index starts 0, less than declared count, exact expected clear
length (128 KiB except final chunk). Nonce = 4 zero bytes || uint64be(i),
under the chunk key. AAD = C || ASCII("/chunk") || uint32be(i) ||
uint32be(clear_length). Payload = ciphertext || 16-byte tag.
Each pair (chunk key, index) is encrypted only once. The last chunk is nonempty;
never use the same T to regenerate any encrypted chunk with changed bytes.

Completion receipt plaintext proposal: version u8=1, status u8=1 (verified
durable attachment), SHA-256(sealed manifest bytes), whole_clear_sha256.
AES-GCM under receipt key, nonce 12 zero bytes, AAD = C || ASCII("/receipt").
Only one immutable completion proof per T; retransmit stored exact bytes.
No "read" or "played" proof in v1; a cancellation must not use the completion
receipt key/nonce. No receipt until all authenticated chunks and whole-file
digest match and the local encrypted storage has committed. Reserve the
receipt nonce use durably, persist its exact ciphertext before network exposure.
If recovery cannot prove which proof ciphertext was persisted, do not
re-encrypt it; the sender stays unconfirmed and a new transfer ID is required.

T must be reserved durably before key/nonce use. If there is ambiguity after a
crash about what was encrypted, abandon that incomplete T; retain a replay
tombstone and allocate a new ID for a new attempt. Never reopen a potentially
changed document to recreate ciphertext under a previously used key/nonce.

The detailed codec, limits, capability transcript, keys/test vectors and error
taxonomy must be frozen and reviewed in 14-C2 before integrating any live
transport. A parser must reject malformed versions, lengths, counts,
noncanonical encodings, invalid UTF-8, overflow and trailing bytes before crypto
or large allocation where possible.

## 6. Proposed server contract (not deployed)

Dedicated function with custom group authorization (existing group token
verification) AND mailbox capability authorization on every operation.
No URL query secrets, no public objects, no client database/service-role secrets.
Use existing mailbox reader and writer capabilities only through HTTPS headers
or bounded binary request data. Never log capabilities, manifest plaintext,
source file names, keys or request bodies. Verify group token before processing
requests; enforce streaming request size and timeouts even when Content-Length
is missing/untrusted. Private schema with revoked public/anon/authenticated
privileges, RLS defense in depth; no Data API exposure. Use a narrowly scoped
server DB role/service access; existing mailbox lookup needs only the necessary
read rights. Do not deploy broad security-definer grants.

Server derives mailbox identity by hashing and matching existing registered
capabilities, not by accepting caller-provided mailbox IDs:
- sender reserve/put/commit/status/receipt poll: sender's own reader capability
  AND destination writer capability; verify both against registered boxes.
  bind the reservation to the two resolved mailbox identities.
- receiver list/fetch/complete/reject: receiver's own reader capability;
  constrain every returned/modified object to its destination mailbox.
- cancellation by sender: verify original ownership and both capabilities.
  It is best effort; it cannot erase already delivered/exported data.
- support challenge/reply is a separate small bounded, expiring control object
  with same mailbox authorization; app verifies cryptographic transcript.

Logical private entities, names to finalize later:
  transfer(owner_box, destination_box, T, declared_bytes, chunk_count,
           sealed_manifest, manifest_cipher_digest, state, expires_at)
  chunk(transfer_pk, index, ciphertext, digest, actual_bytes)
  terminal(transfer identity, completion proof or terminal reason, expires_at)
  reservation counters and day/rate buckets.
Primary/unique keys cover route + T and transfer + index. Index destination
+ state and expiry for polling/cleanup. Foreign key cleanup is bounded and
atomic. Keep payload type bytea. Avoid unbounded scans on every request.

State model: RESERVED -> UPLOADING -> COMMITTED -> COMPLETE
or terminal REJECTED / CANCELLED / EXPIRED. Delivery states are monotonic.
The receiver lists COMMITTED only; receipt proof is exposed to sender only
after complete. A server state alone is not verified delivery. Sender validates
the authenticated proof and manifest binding. Server checks exact public sizes,
indexes and completeness, but never claims to validate plaintext content.
Reservation counts incomplete transfers and charges full declared budget up
front under transaction locks on counters/boxes (fixed lock order).
Idempotency: same scoped T and same manifest/data bytes -> return original
outcome, differing bytes -> conflict and reject, not overwrite. Commit only if
all expected indices/sizes present; no late additions/overwrites. Quotas
and release transitions are serialized; terminal records preserve replay
identity separately from payload quota. No double refund on repeat requests.
Reserve a terminal slot with each admitted transfer; do not silently evict
unexpired tombstones when the separate quota fills. Reject new admissions instead.
Server cleanup deletes payloads at completion/rejection/cancel/expiry and fixed
TTL, while retaining bounded terminal records for retry and proof retrieval.
Actual retention and quota behavior must be regression-tested; legacy text
tables/functions/migrations remain intact.

Capability registration/freshness, endpoint path handling and custom JWT
verification need explicit Supabase security review before deployment.
No secrets from Vault/DB are needed for 14-C1 or C2 offline development.

## 7. Android lifecycle and storage

Proposed packages/modules (new files; not implemented here):
- media/codec: pure Kotlin strict manifest, chunk codec, KDF adapter and vectors.
- media/storage: app-private noBackupFilesDir spool and durable journal; locally
  wrap any persisted derived keys/metadata with Android Keystore AES-GCM.
  Never put plaintext keys or private metadata in shared storage, logs, crash
  reports, backups or intents. Persist only encrypted attachment bytes.
- media/transport: separate bounded requests, one chunk at a time, exact
  immutable retry, capability negotiation, pause/resume, fixed expiry.
- media/ui: system document picker, explicit send/download/export and verified
  attachment cards. Do not add controls with fake behavior.

Use ACTION_OPEN_DOCUMENT / CATEGORY_OPENABLE with read grant (Android API 24+).
Read via ContentResolver stream; reported size/name/MIME are untrusted hints.
No automatic image recompression in this pilot; larger files are rejected
with a clear size-limit message.
No broad storage permission and no raw path conversion. Check real read count
and chunk limits, including unknown lengths: cap + 1 detects oversize. Import
on IO dispatchers, cancellable, using bounded buffers. The original selected file
is never modified. Stream into a new immutable encrypted spool while hashing.
Seal manifest after final count/hash are known, then atomically mark the journal
ready for upload. No plaintext temporary file. Store T allocation before
encryption; stage writes using temp + durable commit/rename as appropriate.
Clear byte arrays best-effort; do not claim JVM-memory erasure guarantees.

Recipient downloads to encrypted temporary store. For each index, verify GCM
tag, exact size, order/duplicate rules, update SHA-256; never mark ready before
complete authenticated manifest, all chunks, size and digest validation and
durable local commit. Keep encrypted bytes at rest; decrypt only on explicit
preview/export. Interrupted/failed/revoked transfers expose no partial
plaintext. Journal recovery verifies phase, immutable cipher hashes and pins;
orphan temp files are bounded and cleaned. Local quota/replay ledger is separate
from existing text DB. The original source directory and text tables stay
unchanged. Explicit local export uses user-selected ACTION_CREATE_DOCUMENT,
after warning that the export is outside app encryption. Do not promise secure
deletion from flash storage or control over other apps.

Treat names and MIME as hostile. Use generated internal names; reject traversal,
controls, bidi-spoofing labels or sanitize for display with an indicator.
No automatic execution/intent, archive extraction or remote URL loading.
Preview JPEG/PNG only after verification, validated signature, pixel cap
(e.g. 12 megapixels) and bounded decoding; generic file types only get explicit
export/open confirmation. No audio recording, microphone permission, video
decoding or call controls are enabled by this pilot.

UI state: Preparing -> Ready -> Uploading (confirmed bytes) -> Server accepted
-> Downloading (verified bytes) -> Delivered (verified proof).
Paused, expired, rejected and failed are distinct. Never equate upload to
delivery, attachment manifest viewing to read receipt, or local progress to a
validated remote event. Text remains usable when media is unavailable, old
peer, expired or refused. Preserve FLAG_SECURE and current trust rules.

## 8. Milestones and acceptance gates

| Phase | Deliverable and required checks |
|---|---|
| 14-C1 | Source audit and this architecture; no runtime changes |
| 14-C2 | Offline Kotlin format/KDF/AEAD helpers; known-answer and adversarial tests, independent deterministic vectors; not connected to UI/server |
| 14-C3 | Encrypted local spool, replay journal, pin lifecycle integration; Android instrumented crash/restart/quota/revocation tests; server transport contract frozen |
| 14-C4 | Additive migration + separate endpoint in local/test environment; auth isolation, atomic quotas, duplicate conflicts, TTL, fault injection; no live deployment without approval |
| 14-C5 | Document picker + encrypted import, download/export, opt-in negotiation, actual progress; two upgraded devices, text compatibility |
| 14-C6 | E2E acceptance, network interruption, old client, negative security tests, free usage measurement, explicit pilot deployment gate |
| Later | Larger video/voice messages via reviewed storage/direct transport; real-time calls need separate WebRTC/signaling and media-E2EE design |

C2 acceptance matrix: length 0/max/max+1, chunk first/last/single, malformed
header, overflow, truncated tag, wrong key, wrong sender/recipient, wrong T,
wrong index/length, reorder, duplicate, modified ciphertext/manifest/receipt,
Unicode metadata, trailing bytes, version mismatch, HKDF vectors, GCM vectors,
wrong-direction proof, exact ciphertext retry, re-encryption prohibition.
State/storage tests: crash before/after reserve, temp write, journal commit,
commit lost response, retry after existing row, revocation concurrent with IO,
replayed terminals, quota races, missing chunks, stale capability challenges,
receipt after expiration, source URI revocation, storage full, memory bounds.
Server tests: cross-mailbox authorization, valid group token without caps,
writer cannot read destination, reader cannot fetch other inbox, no Data API
access, bounded bodies, parallel reservation, compare-and-set state, quota
release exactly once, TTL, rate limiting, existing text unchanged.
UI tests: old client text works, unsupported media disabled, images/file
unknown size, long filenames, portrait/landscape, cancel/pause/retry, no
partial preview, verified delivery only, no secret/plaintext logs, text
delivery/read behavior unchanged.

Before rollout: run existing 39 JVM tests plus new suites, relevant Android
instrumented crypto/lifecycle tests on device and emulator, and two-device
end-to-end regressions with real files and hostile inputs. Use non-sensitive
fixtures. Confirm backups/rollback procedure, server resource budget and obtain
explicit decision for live migration. Do not present as production-ready or
safe for confidential communications without independent protocol/security review.

## 9. References checked 2026-12-18

- Existing 14-C1 export above (source of project-specific limits; not live inspection).
- RFC 5869, HKDF: https://www.rfc-editor.org/rfc/rfc5869
- NIST SP 800-38D, GCM: https://csrc.nist.gov/pubs/sp/800/38/d/final
- Android system document picker: https://developer.android.com/training/data-storage/shared/documents-files
- Supabase Edge Functions limits: https://supabase.com/docs/guides/functions/limits
- Supabase database-only free-project budget: https://supabase.com/kb/faqs/platform/database-only-cost
- Supabase private bucket model (potential later storage option): https://supabase.com/docs/guides/storage/buckets/fundamentals
- Supabase changelog: https://supabase.com/changelog.md
