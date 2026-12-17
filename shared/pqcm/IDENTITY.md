# Phase 04 — local identity and pinned peers

Use AndroidIdentityVault.open(context) on a worker thread. Provision only
after an explicit first-use decision. publicKey() returns the 1984-byte
composite public key. No private key is returned to the UI. A 64-byte
random seed (32 bytes each for ML-DSA-65 and Ed25519) and the contact
records share a versioned AES-256-GCM file in noBackupFilesDir. The
wrapping key is an Android Keystore key. Signing runs in software and
private material does enter app memory. Hardware isolation of the signing
keys and guaranteed JVM erasure are not claimed.

## Contact and handshake contract

- Bind a stable contact UUID to a full composite public key. The user must
  compare the full lowercase SHA-256 fingerprint independently, e.g. on
  the other phone in person. Never automatically approve a fingerprint
  supplied by the relay or computed from an unverified incoming message.
- enroll requires the independently verified fingerprint. There is no
  implicit enrollment, overwrite, or key rotation. A key cannot be
  enrolled under a second UUID in the same vault, even after revocation.
  Limit: 512 distinct peer entries including revoked entries.
- snapshot returns a trusted Pin. revoke requires the exact current Pin.
  revokedSnapshot retrieves the disabled state after reopening. retrust
  requires that disabled Pin and renewed verification of the same key.
  A replacement key requires a separate future rotation workflow.
- start(pin).frame is M1. respond(pin, m1, reserve).frame is M2. The
  responder's reserve callback must durably admit the authenticated M1
  or reject replay. The caller owns reservation cleanup on failure.
  Initiator accept(m2) returns the M3 step. Responder accept(m3)
  returns staged M4 and keys. Initiator accept(m4) returns keys.
  Close all unused steps, staged outputs and confirmation results.
- Each step checks the pinned revision. These are point-in-time checks,
  not an atomic transaction with the session store. The coordinator must
  still revalidate at installation and publication, bind the role, reject
  expired sessions, invalidate active handles on revocation and withhold
  M4 until authorized durable installation. This patch does not attach
  the flow to ChatActivity or replace the LAN QR demo.

Writes use a lock, a synced temporary file, rename and verified readback.
Missing keys, damaged ciphertext and unfinished writes stop access.
Never auto-reset after failure. No recovery from storage rollback, backup
restore, uninstall or lost keys is implemented. An authenticated older
snapshot may restore older trust state. Enrollment and revocation have
no UI yet.

IdentityVaultTest uses disposable JVM keys and files. DeviceIdentityTest
is a separate Android test using an isolated test alias and directory.
