# Device pairing

Open “QR orqali juftlash” on both phones. Keep one display visible while
the other scans its four rotating frames. Compare every group of the SHA-256
fingerprint against the other device screen in person before confirming.
Repeat in the opposite direction. Cancel on any mismatch. The two device
fingerprints normally differ. Compare the same device on both screens.

Each PQCI1 frame carries a 64-digit uppercase hex SHA-256 digest of the
complete 1984-byte public key, a 1-based index and 496 bytes of that key in
uppercase hex. Colons delimit fields. Repeated identical frames are harmless.
The digest groups the four chunks. A party that supplies its own key can also
supply its digest, so the independent comparison matters. Anyone who scans
the code can identify the device again. Keep the screen private.

Confirmation reuses an existing trusted contact or enrolls a new UUID.
Scanning cannot restore a revoked contact. A new key creates a different
identity. Review and revoke obsolete contacts separately. Use the saved
pin with AndroidHandshake.lan. The relay credential (PQCH1) is separate.
This screen does not connect to the relay or modify legacy conversations.
