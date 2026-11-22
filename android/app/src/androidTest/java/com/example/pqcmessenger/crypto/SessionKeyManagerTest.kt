package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SessionKeyManagerTest {

    @Test
    fun bothPeersDeriveSameSessionKey() {
        val kem = MlKem768()
        val manager = SessionKeyManager()

        val pair = kem.generateKeyPair()
        val publicKey = pair.public as MLKEMPublicKeyParameters
        val privateKey = pair.private as MLKEMPrivateKeyParameters

        val encapsulated = kem.encapsulate(publicKey)
        val receiverSecret = kem.decapsulate(
            privateKey,
            encapsulated.ciphertext
        )

        assertArrayEquals(
            encapsulated.sharedSecret,
            receiverSecret
        )

        val salt = manager.generateSalt()

        val sender = manager.derive(
            "session-001",
            encapsulated.sharedSecret,
            salt
        )

        val receiver = manager.derive(
            "session-001",
            receiverSecret,
            salt
        )

        assertEquals(32, sender.key.size)
        assertArrayEquals(sender.key, receiver.key)
    }

    @Test
    fun differentSessionIdsProduceDifferentKeys() {
        val manager = SessionKeyManager()

        val secret = ByteArray(32) {
            it.toByte()
        }

        val salt = manager.generateSalt()

        val first = manager.derive(
            "session-A",
            secret,
            salt
        )

        val second = manager.derive(
            "session-B",
            secret,
            salt
        )

        assertFalse(
            first.key.contentEquals(second.key)
        )
    }

    @Test
    fun differentSaltsProduceDifferentKeys() {
        val manager = SessionKeyManager()

        val secret = ByteArray(32) {
            it.toByte()
        }

        val first = manager.derive(
            "session-A",
            secret,
            ByteArray(32) { 1 }
        )

        val second = manager.derive(
            "session-A",
            secret,
            ByteArray(32) { 2 }
        )

        assertFalse(
            first.key.contentEquals(second.key)
        )
    }
}
