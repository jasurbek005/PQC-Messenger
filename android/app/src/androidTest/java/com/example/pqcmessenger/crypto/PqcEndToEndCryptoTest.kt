package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import javax.crypto.AEADBadTagException

@RunWith(AndroidJUnit4::class)
class PqcEndToEndCryptoTest {

    @Test
    fun kemDerivedKeyEncryptsAndDecryptsMessage() {
        val kem = MlKem768()
        val manager = SessionKeyManager()
        val encryption = SessionEncryption()

        val pair = kem.generateKeyPair()
        val publicKey = pair.public as MLKEMPublicKeyParameters
        val privateKey = pair.private as MLKEMPrivateKeyParameters

        val encapsulated = kem.encapsulate(publicKey)
        val receiverSecret = kem.decapsulate(
            privateKey,
            encapsulated.ciphertext
        )

        val sessionId = "pqc-session-001"
        val salt = manager.generateSalt()

        val senderKey = manager.derive(
            sessionId,
            encapsulated.sharedSecret,
            salt
        ).key

        val receiverKey = manager.derive(
            sessionId,
            receiverSecret,
            salt
        ).key

        val message = "Salom, PQC Messenger!".toByteArray()
        val aad = sessionId.toByteArray()

        val encrypted = encryption.encrypt(
            senderKey,
            message,
            aad
        )

        assertFalse(message.contentEquals(encrypted))

        val decrypted = encryption.decrypt(
            receiverKey,
            encrypted,
            aad
        )

        assertArrayEquals(message, decrypted)
    }

    @Test
    fun wrongSessionKeyCannotDecryptMessage() {
        val manager = SessionKeyManager()
        val encryption = SessionEncryption()

        val secret = ByteArray(32) { it.toByte() }
        val salt = manager.generateSalt()

        val correctKey = manager.derive(
            "session-A",
            secret,
            salt
        ).key

        val wrongKey = manager.derive(
            "session-B",
            secret,
            salt
        ).key

        val encrypted = encryption.encrypt(
            correctKey,
            "Secret message".toByteArray()
        )

        try {
            encryption.decrypt(wrongKey, encrypted)
            fail("Wrong session key must fail")
        } catch (_: AEADBadTagException) {
        }
    }

    @Test
    fun modifiedAadFailsAuthentication() {
        val encryption = SessionEncryption()
        val key = ByteArray(32) { it.toByte() }

        val encrypted = encryption.encrypt(
            key,
            "Authenticated message".toByteArray(),
            "session-A".toByteArray()
        )

        try {
            encryption.decrypt(
                key,
                encrypted,
                "session-B".toByteArray()
            )
            fail("Modified AAD must fail")
        } catch (_: AEADBadTagException) {
        }
    }
}
