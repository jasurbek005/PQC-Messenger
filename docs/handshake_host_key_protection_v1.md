# Managed session key protection v1

Linux research profile. The Python dependency is cryptography with AESGCM.
The test handshake uses synthetic KEM and signature adapters.

## Provisioning

Supply a dedicated random 32-byte wrapping key from an external trusted source.
Keep it outside SQLite and reuse the same key across opens of that database.
Never copy fixture keys into an application. The caller manages the key lifetime,
usage limits, backups and rotation. Rotation and migration are not implemented.
The provider keeps key material in process memory and makes no zeroization guarantee.

```python
from integrated_key_protection_v1 import SessionKeyProtector
from integrated_managed_connection_v1 import ManagedConnection
from integrated_managed_coordinator_v1 import ManagedCoordinatorStore

protector = SessionKeyProtector(kek)
writer = ManagedConnection(owner, authority=auth, key_protector=protector)
writer.open()
try:
    # First provisioning only. The selected journal mode must already match.
    writer.initialize_schema(authority=auth, journal_mode="DELETE", with_sessions=True)
    store = ManagedCoordinatorStore(writer, authority=auth)
    # Pass store to the coordinator while the connection remains open.
finally:
    writer.close()
```

On subsequent opens, run any explicit restart inspection before ordinary transactions.
Use the protector on every connection. Do not retry with the synthetic profile
after an error. The key_check table stores a single AES-GCM encryption of empty
bytes with a fresh 12-byte IV followed by the 16-byte tag. Its associated data is
ASCII PQC-Messenger/handshake/key-check followed by bytes 00 01 01.
A missing proof or wrong key blocks protected session installation and inspection.
Only an empty database can be provisioned. Existing fixtures remain synthetic.

## Binary format

Each 94-byte record starts with hex 01 01 (version and AES-256-GCM algorithm).
A fresh 12-byte OS random IV, 64 ciphertext bytes and a 16-byte tag follow.
Plaintext order is local send key then local receive key, each 32 bytes.
Never reuse an IV with the same key. No caller-supplied IV is accepted.

Concatenate these fixed-length AAD fields in order. Integers are unsigned big endian.

| Field | Bytes |
|---|---:|
| ASCII PQC-Messenger/handshake/session-keys plus one NUL | 37 |
| Record header | 2 |
| Protocol version 1 | 1 |
| Protocol suite 1 | 2 |
| Role | 1 |
| Generation and trust revision | 8 each |
| Local identity and peer identity | 1984 each |
| Handshake ID and replay key | 32 each |
| Installation ID | 32 |
| Binary session ID | 32 |
| TH5 | 64 |

Unwrap is a cryptographic primitive. It provides no authorization to publish
traffic. The managed coordinator requires reconciliation. Mutable counters,
trust rows, database rollback and whole-database substitution are outside
the protection of the envelope. The application must select the protected
profile independently of database contents. Android Keystore integration,
packet encryption and authenticated migration remain separate work.
