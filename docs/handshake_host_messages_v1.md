# Encrypted packets for the Linux handshake model

This experimental format applies to local simulations. It has no Android or
wire compatibility commitment. Run python3 -B demo_encrypted_message_v1.py from
tests/handshake. The demonstration uses temporary databases, synthetic handshake
providers and public test keys. Never supply private data to the demonstration.

## API and admission

The coordinator store admits the exact live handle after ESTABLISHED.
Use protected stores. A structural fixture without a protector cannot send
or receive. Call store.encrypt_message(handle, body) with immutable bytes and
pass the resulting packet to peer_store.decrypt_message(peer_handle, packet).
Drop local access with store.close_traffic(handle). This leaves the durable
session intact. Session IDs alone grant no access. Reopening an old session
after process restart is deliberately unsupported in this profile.

## Packet format

The 50-byte header uses unsigned big-endian integers.

| Offset | Size | Content |
|---|---|---|
| 0 | 4 | ASCII PQCM |
| 4 | 1 | Version 1 |
| 5 | 1 | Sender role 1 initiator or 2 responder |
| 6 | 32 | Binary session ID |
| 38 | 8 | Counter starting at zero |
| 46 | 4 | Body length from 1 through 65536 |
| 50 | variable | AES-256-GCM ciphertext followed by the 16-byte tag |

AAD is ASCII PQC-Messenger/host-message/v1, one zero byte and the exact header.
The nonce concatenates a 4-byte sender role and the 8-byte counter.
Use the installed directional traffic keys unchanged. This host experiment
assumes a fresh key per session and direction, dedicated to this format.
Do not use these keys with another packet format. The local cap is 2^24
counter reservations per direction, including failed encryption attempts.

## Commit boundaries and limitations

The sender commits a counter reservation before encrypting. It rechecks the
active session, trust revision, wrapped keys and counters in the sealing
transaction. A failed seal consumes that reservation. The receiver returns
plaintext only after committing the authenticated high-water mark. Strictly
increasing counters allow gaps and reject late packets. There is no reorder
buffer, retransmission protocol or guaranteed delivery. A crash after receive
commit can lose a message before the application sees it.

The in-memory counter check blocks unexpected changes for that live handle.
It cannot detect rollback of an entire machine snapshot. No durable traffic
resume, key rotation, transport, rate limiting or ratchet is provided.
Packet creation does not authorize later network publication.
