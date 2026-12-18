# 14-C3-B local media coordinator

Based on c28629f. MediaTransfers is a blocking, internal worker API created by
MailStore.media(). No worker, network, screen, picker or automatic download is
enabled here. No new permissions, schema migration or server configuration.

- Production key reads use MailStore.current. The final 32 bytes of the 64-byte
  peer secret and 96-byte own secret drive opposite payload directions. Reverse
  direction authenticates receipts. The coordinator clears transient mailbox
  copies and roots on exit. No JVM memory erasure guarantee.
- Calls require an active pin. Database publication runs under withCurrent.
  Provider reads are outside locks. Check again before any future network send
  or UI publication. A blocked read can only finish when its provider returns;
  the caller owns cancellation and stream closure. A block is a pause. A
  revoked revision loses access. AddressBook deletion purges journal contents
  before finalizing DELETING, retaining tombstones. A missing key or ledger
  can leave deletion pending for review.
- Reserve each fresh random ID before encoding. Stage up to 2 MiB of ciphertext
  plus overhead in memory and reject oversize, empty and stalled sources.
  On failure abandon the ID. Retry only stored outgoing ciphertext.
- Accept only after user consent. Replay a bounded prefix on append, authenticate
  each chunk and recheck the whole digest at completion. This trades up to
  quadratic work at 16 chunks for restart simplicity. Each complete() reserves
  proof exactly once or reuses a saved proof. An ambiguous proof cannot be
  regenerated. Confirm authenticates the reverse proof before DELIVERED.
- The pilot still needs transport scheduling, discovery of pending IDs,
  negotiated capabilities, expiry, consent UI and a final transport contract.
  Handles require the caller to know the transfer ID. No plaintext preview.
  No production rollback protection against a compromised device.
- Six JVM import tests and six Android tests add to C3-A. Device tests create
  temporary vaults with fixture wrapping keys, synthetic mailbox arrays and
  randomly named isolated Android Keystore journal aliases. They do not use
  production contacts or exercise a live MailStore exchange. Closing and
  reopening simulates recovery, not abrupt OS power loss. Test a real pair
  and live contact lifecycle on disposable accounts before rollout.
