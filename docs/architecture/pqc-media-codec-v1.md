# PQCM Media v1 — C2 offline codec
Baseline: 6d30b1e, feature/pqc-messenger-v2-ui.
Scope: offline attachment codec implementation and JVM tests only.

Implements the manifest, chunk and completion receipt draft in
[pqc-media-v1.md](pqc-media-v1.md), section 5. Existing text, pairing, mail
transport, database, manifest permissions, and Supabase are unchanged.
The existing Bouncy Castle 1.83 dependency supplies RFC 5869 HKDF-SHA-256.
JCA AES/GCM/NoPadding handles authenticated encryption with a 128-bit tag.
This is an experimental codec, not an independently reviewed protocol.

## API and mandatory integration conditions

- MediaContext(sender, recipient, transferId) takes three 32-byte values in
  original sender-to-recipient direction. It copies the identifiers and
  rejects equal sender and recipient. A receipt uses the *same* context and
  the reverse directional root.
- MediaSender is a one-shot streaming encoder. Pass consecutive clear chunks
  (1 to 131072 bytes), with only the final chunk possibly short. The sender
  computes the whole-file digest and total size before sealing one manifest.
  The manifest and ciphertext must be stored exactly, including all tags.
- MediaReceiver authenticates and strictly parses the manifest first.
  Calling openChunk requires the next exact index and expected size; failure
  closes the instance. finish refuses incomplete files and requires the
  complete plaintext digest match. It yields a MediaVerified token.
  Clear chunks returned by openChunk MUST remain internal to the importer
  until the whole-file check and durable encrypted storage commit finish.
- MediaVerified.sealReceiptAfterDurableCommit reserves one completion proof
  in memory. Its name describes its caller precondition; the codec cannot
  itself prove a durable write. MediaReceipt.verify checks an authenticated
  receipt against the original immutable sender manifest and file digest.
  A server success response or a verified manifest alone is not delivery.
- The caller must generate and durably reserve a new 32-byte ID before
  constructing a sender, and persist the actual immutable ciphertext before
  making any network request. A crash with ambiguous nonce use must tombstone
  the ID. Never recreate a sender or a receipt sealer for an already used
  key/nonce; restart an abandoned attachment with a new ID. The in-memory
  one-shot guard is **not a persistent replay/nonce ledger**.
- C3 must add durable reservations, replay ledger, encrypted local spool,
  atomic proof journal, and pin/revocation checks before connecting these
  classes to real contacts or transport. The codec has no UI or socket
  integration. Capability negotiation remains a separate unimplemented
  protocol; its transcript must be frozen before a live media path.
- Sensitive byte arrays are cleared where practical, without any claim of
  guaranteed JVM/provider memory erasure.

## Canonical validation choices

Manifest remains big-endian and version 1, with header size 46 bytes.
Maximum clear manifest size is 428 bytes; encrypted size is at most 444.
The MIME hint is a strict ASCII token/token pair (no parameters) using
letters, digits and !#$&^_.+- in each token. Names are 1–255 UTF-8 bytes,
strictly encoded, nonblank, not "." or "..", with no path separators,
ISO control characters, Unicode FORMAT or line/paragraph separators.
The name is display metadata only; generated internal names and explicit
user destination selection are still required. No Unicode normalization
is applied. Empty files, invalid counts, overflow, malformed/trailing
bytes and unknown versions are rejected.

Limits: 2 MiB clear data, 128 KiB clear chunks, 16 maximum chunks, 16-byte
GCM tags. Verification permits only sequential chunks. The next storage
layer may receive/retry duplicates, but must deduplicate exact ciphertext
before handing it to the verifier. A mismatch is terminal.

## Verification

The JUnit suite uses RFC 5869 test case 1, a zero-key AES-256-GCM known
answer, and independent wire-format fixtures generated using Python's
cryptography HKDF and AESGCM, including index 1. Fixed test keys and IDs
are exclusively for tests. Additional tests exercise maximum size,
strict metadata, modified and truncated ciphertext, invalid versions,
wrong root/route/ID, wrong index, incomplete files, incorrect digest,
incorrect receipt state/binding, and one-shot encoders.

Independent fixture generation (Python 3 with cryptography installed):

```python
import struct, hashlib
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

S, R, T = bytes(range(32)), bytes(range(32,64)), bytes(range(64,96))
F, V = bytes(range(96,128)), bytes(range(128,160))
C = b'PQCM/media/1' + S + R + T
def key(root, label):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=T,
                info=C+label).derive(root)
data, mime, name = b'abc', b'text/plain', b'a.txt'
digest = hashlib.sha256(data).digest()
manifest = b'PQMF' + struct.pack('>BIH',1,len(data),1) + digest
manifest += struct.pack('>BH',len(mime),len(name)) + mime + name
sealed = AESGCM(key(F,b'/manifest')).encrypt(bytes(12),manifest,C+b'/manifest')
chunk = AESGCM(key(F,b'/chunk')).encrypt(bytes(12),data,C+b'/chunk'+struct.pack('>II',0,3))
second = AESGCM(key(F,b'/chunk')).encrypt(struct.pack('>IQ',0,1),data,C+b'/chunk'+struct.pack('>II',1,3))
receipt = AESGCM(key(V,b'/receipt')).encrypt(bytes(12),
    b'\x01\x01'+hashlib.sha256(sealed).digest()+digest,C+b'/receipt')
for item in (manifest, chunk, sealed, receipt, second):
    print(item.hex())
```

References:
- RFC 5869: https://www.rfc-editor.org/rfc/rfc5869
- NIST SP 800-38D: https://csrc.nist.gov/pubs/sp/800/38/d/final
