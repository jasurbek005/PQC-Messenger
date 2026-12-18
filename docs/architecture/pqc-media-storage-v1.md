# Media v1 — Phase 14-C3-A: local ciphertext journal foundation

Baseline: 5836468, feature/pqc-messenger-v2-ui.
Storage audit SHA-256: c0c43930f8324bdf573a6b1953989cb4602ebbd9779d5c5eb1af89255d3e9814

This patch adds new files only. It deliberately has no production call sites.
Do not enable media until C3-B adds the trust/crypto coordinator and tests.
No text protocol, Room schema, existing key, manifest permission, UI or relay change.

## Decisions

- One private SQLite file (media14.sqlite in noBackupFilesDir) holds the
  immutable encrypted manifest, chunks and proof in individual BLOB rows.
  SQLite transactions replace a separate filesystem spool + rename protocol.
  No plaintext file, MIME, name or payload key is written by this layer.
  Transfer size, chunk count/progress, direction-bound scope hashes and opaque
  IDs are local metadata, not encrypted by this layer.
- Use rollback journaling, synchronous FULL, foreign keys and transactions.
  Production owner assumes the existing single-process Android app. It opens
  once per process; no additional processes or independent openers allowed.
- A distinct Android Keystore AES-GCM key authenticates the format marker.
  Existing key without file, or file without key, fails closed.
  The corruption callback does not delete the database. A failed initial
  creation may need manual review. Never automatically reset the ledger/key.
  The marker is not a MAC for every database row and does not prevent malicious
  OS rollback, app-data clearing/uninstall or replacement with an old valid DB.
  Root/device compromise and manual restoration are outside this pilot model.
- 32 MiB global logical reservation including chunk tags, max sealed manifest
  and proof. Outgoing reserves the worst case before encryption and shrinks
  on commit. Incoming reserves authenticated clear size plus overhead.
  SQLite overhead, journal pages, indexes, freed pages and temporary JVM
  memory are not included; physical disk use can exceed the logical budget.
- Up to two ENCODING/RECEIVING rows per revision/direction scope. READY
  payloads still consume byte quota; later transport states/expiry must
  separately bound active uploads. A 4096-ID scope cap and 32768 global ID cap
  include active and terminal rows. No ID eviction; exhaustion fails closed.
  Contact purge refunds payload bytes but keeps ID tombstones indefinitely.
- Outgoing: reserve -> ENCODING -> READY, or TOMBSTONE. Cold reopen
  abandons ENCODING, never reseals a prior ID. Exact saved bytes are the
  sole retry source.
- Incoming: RECEIVING -> READY -> PROOF_RESERVED -> PROOF_READY;
  discard from any stage -> TOMBSTONE. Same manifest and identical chunk
  retry are idempotent only during RECEIVING; conflicting data or scope
  fails. Partial data is available only to the future internal verifier.
  No preview/export API. Proof nonce reservation commits before encryption.
  An in-memory live reservation is consumed before persisting proof.
  After a restart PROOF_RESERVED remains unusable for proof generation or
  persistence. PROOF_READY returns exact bytes. A lost proof stays lost.
- Logical deletes do not promise secure erasure of flash/storage pages.

## C3-B integration requirements (not implemented in C3-A)

MediaJournal is a trusted internal persistence primitive, not a security
boundary on its own. It does not verify GCM tags, fingerprints, manifest
bindings or whole-file digests. The coordinator MUST:
1. Derive scope only from an active IdentityVault.Pin, check the pin at
   each storage transition and result publication, and prevent mutable IDs or
   arrays crossing async boundaries. Never give raw journal handles to UI.
2. Reserve outgoing ID before MediaSender construction; import bounded source
   on IO, freeze exact ciphertext, abandon on failures. Use only scoped
   MailStore key operations with direction-correct roots; never expose keys.
3. Authenticate manifest before incoming admission, replay saved chunks into
   MediaReceiver after restart, verify each new chunk before append, verify
   all bytes and digest before commitVerified. Recheck current pin at commit.
   Ensure immutable verified context/proof matches the transfer ID and route.
4. Reserve proof before sealing and only persist the resulting ciphertext
   in same process. Never regenerate ambiguous proofs. Verify receipts on
   sender side; add durable delivered state as transport is defined.
5. Integrate deletion with existing DELETING state, never restore access on
   failure; block/re-pair prevents access. Test concurrent revocation, quota,
   failed writes, process death, key loss and incorrect proof/metadata.
6. Freeze the server transport contract before C4 and keep old clients/text
   unaffected. No production instantiation of AndroidMediaStorage yet.

## Tests
Six JVM bounds/scope tests plus existing 26 codec tests. Nine instrumented
SQLite tests use disposable cache DBs with synthetic markers and fixtures;
they check restart abandonment, immutable ciphertext, ID/scope collision,
purge, per-scope/global budget, partial resume, duplicate conflict, proof
reservation and incomplete commit. These are close/reopen simulations, not
physical power-loss tests. They do not exercise production Keystore key loss
or IdentityVault revocation; those remain C3-B acceptance gates.
