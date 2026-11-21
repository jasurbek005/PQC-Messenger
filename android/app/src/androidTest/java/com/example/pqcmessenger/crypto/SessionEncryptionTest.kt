package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.security.SecureRandom
import javax.crypto.AEADBadTagException

@RunWith(AndroidJUnit4::class)
class SessionEncryptionTest {

    @Test
    fun fullPostQuantumEncryptionRoundTrip() {
        val kem = MlKem768()
        val session = SessionEncryption()

        val keyPair = kem.generateKeyPair()

        val publicKey = keyPair.public as MLKEMPublicKeyParameters
        val privateKey = keyPair.private as MLKEMPrivateKeyParameters

        val encapsulated = kem.encapsulate(publicKey)
        val recoveredSecret = kem.decapsulate(
            privateKey,
            encapsulated.ciphertext
        )

        val salt = ByteArray(32)
        SecureRandom().nextBytes(salt)

        val senderKey = session.deriveSessionKey(
            encapsulated.sharedSecret,
            salt
        )

        val receiverKey = session.deriveSessionKey(
            recoveredSecret,
            salt
        )

        assertArrayEquals(senderKey, receiverKey)

        val message = "Salom, PQC Messenger!".toByteArray()
        val encrypted = session.encrypt(senderKey, message)
        val decrypted = session.decrypt(receiverKey, encrypted)

        assertArrayEquals(message, decrypted)
    }

    @Test
    fun modifiedCiphertextIsRejected() {
        val session = SessionEncryption()
        val key = ByteArray(32)
        SecureRandom().nextBytes(key)

        val encrypted = session.encrypt(
            key,
            "Maxfiy xabar".toByteArray()
        )

        encrypted[encrypted.lastIndex] =
            (encrypted.last().toInt() xor 1).toByte()

        try {
            session.decrypt(key, encrypted)
            fail("Modified ciphertext must be rejected")
        } catch (expected: AEADBadTagException) {
            // Authentication failure is expected.
        }
    }

    @Test
    fun wrongSessionKeyIsRejected() {
        val session = SessionEncryption()
        val random = SecureRandom()

        val correctKey = ByteArray(32)
        val wrongKey = ByteArray(32)

        random.nextBytes(correctKey)
        random.nextBytes(wrongKey)

        val encrypted = session.encrypt(
            correctKey,
            "Private message".toByteArray()
        )

        try {
            session.decrypt(wrongKey, encrypted)
            fail("Wrong session key must be rejected")
        } catch (expected: AEADBadTagException) {
            // Authentication failure is expected.
        }
    }

    @Test
    fun correctAadDecryptsSuccessfully() {
        val session = SessionEncryption()
        val key = ByteArray(32)
        SecureRandom().nextBytes(key)

        val aad = "conversation-123".toByteArray()
        val message = "Salom PQC!".toByteArray()

        val encrypted = session.encrypt(key, message, aad)
        val decrypted = session.decrypt(key, encrypted, aad)

        assertArrayEquals(message, decrypted)
    }

    @Test
    fun incorrectAadIsRejected() {
        val session = SessionEncryption()
        val key = ByteArray(32)
        SecureRandom().nextBytes(key)

        val encrypted = session.encrypt(
            key,
            "Maxfiy xabar".toByteArray(),
            "conversation-A".toByteArray()
        )

        try {
            session.decrypt(
                key,
                encrypted,
                "conversation-B".toByteArray()
            )
            fail("Incorrect AAD must be rejected")
        } catch (expected: AEADBadTagException) {
            // Expected authentication failure.
        }
    }

    @Test
    fun wrongKeyWithCorrectAadIsRejected() {
        val session = SessionEncryption()
        val random = SecureRandom()

        val key1 = ByteArray(32)
        val key2 = ByteArray(32)
        random.nextBytes(key1)
        random.nextBytes(key2)

        val aad = "session-001".toByteArray()
        val encrypted = session.encrypt(
            key1,
            "Private message".toByteArray(),
            aad
        )

        try {
            session.decrypt(key2, encrypted, aad)
            fail("Wrong key must be rejected")
        } catch (expected: AEADBadTagException) {
            // Expected authentication failure.
        }
    }
}
