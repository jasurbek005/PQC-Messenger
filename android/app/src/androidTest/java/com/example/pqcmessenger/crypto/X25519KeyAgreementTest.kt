package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.crypto.params.X25519PrivateKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class X25519KeyAgreementTest {

    private val agreement = X25519KeyAgreement()

    private fun hex(value: String): ByteArray {
        return value.chunked(2)
            .map { it.toInt(16).toByte() }
            .toByteArray()
    }

    private fun assertRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid public key was accepted")
        } catch (_: IllegalArgumentException) {
        } catch (_: IllegalStateException) {
        }
    }

    @Test
    fun privateKeyGeneration() {
        val privateKey = agreement.generatePrivateKey()

        assertEquals(32, privateKey.encoded.size)
        assertFalse(
            privateKey.encoded.all { it == 0.toByte() }
        )
    }

    @Test
    fun publicKeyHasCorrectSize() {
        val privateKey = agreement.generatePrivateKey()
        val publicKey = agreement.getPublicKey(privateKey)

        assertEquals(32, publicKey.size)
    }

    @Test
    fun sharedSecretHasCorrectSize() {
        val alice = agreement.generatePrivateKey()
        val bob = agreement.generatePrivateKey()

        val secret = agreement.deriveSharedSecret(
            alice,
            agreement.getPublicKey(bob)
        )

        assertEquals(32, secret.size)
        assertFalse(secret.all { it == 0.toByte() })

        secret.fill(0)
    }

    @Test
    fun bothPeersDeriveSameSecret() {
        val alice = agreement.generatePrivateKey()
        val bob = agreement.generatePrivateKey()

        val aliceSecret = agreement.deriveSharedSecret(
            alice,
            agreement.getPublicKey(bob)
        )

        val bobSecret = agreement.deriveSharedSecret(
            bob,
            agreement.getPublicKey(alice)
        )

        try {
            assertArrayEquals(aliceSecret, bobSecret)
        } finally {
            aliceSecret.fill(0)
            bobSecret.fill(0)
        }
    }

    @Test
    fun independentKeyPairsAreDifferent() {
        val publicKeys = (0 until 100).map {
            agreement.getPublicKey(
                agreement.generatePrivateKey()
            ).joinToString("") { byte ->
                "%02x".format(byte.toInt() and 0xFF)
            }
        }

        assertEquals(100, publicKeys.toSet().size)
    }

    @Test
    fun differentPeersProduceDifferentSecrets() {
        val alice = agreement.generatePrivateKey()
        val bob = agreement.generatePrivateKey()
        val charlie = agreement.generatePrivateKey()

        val first = agreement.deriveSharedSecret(
            alice,
            agreement.getPublicKey(bob)
        )

        val second = agreement.deriveSharedSecret(
            alice,
            agreement.getPublicKey(charlie)
        )

        try {
            assertFalse(first.contentEquals(second))
        } finally {
            first.fill(0)
            second.fill(0)
        }
    }

    @Test
    fun invalidPublicKeyLengthsRejected() {
        val privateKey = agreement.generatePrivateKey()

        for (size in listOf(0, 1, 16, 31, 33, 64, 1024)) {
            try {
                agreement.deriveSharedSecret(
                    privateKey,
                    ByteArray(size)
                )

                fail("Accepted public key length: $size")
            } catch (_: IllegalArgumentException) {
            }
        }
    }

    @Test
    fun allZeroPublicKeyRejected() {
        val privateKey = agreement.generatePrivateKey()

        assertRejected {
            agreement.deriveSharedSecret(
                privateKey,
                ByteArray(32)
            )
        }
    }

    @Test
    fun lowOrderPublicKeysRejected() {
        val privateKey = agreement.generatePrivateKey()

        val lowOrderKeys = listOf(
            "01" + "00".repeat(31),
            "ec" + "ff".repeat(30) + "7f",
            "ed" + "ff".repeat(30) + "7f",
            "ee" + "ff".repeat(30) + "7f"
        )

        for (encoded in lowOrderKeys) {
            assertRejected {
                agreement.deriveSharedSecret(
                    privateKey,
                    hex(encoded)
                )
            }
        }
    }

    @Test
    fun rfc7748KnownAnswerTest() {
        val alicePrivate = hex(
            "77076d0a7318a57d3c16c17251b26645" +
            "df4c2f87ebc0992ab177fba51db92c2a"
        )

        val alicePublic = hex(
            "8520f0098930a754748b7ddcb43ef75a" +
            "0dbf3a0d26381af4eba4a98eaa9b4e6a"
        )

        val bobPrivate = hex(
            "5dab087e624a8a4b79e17f8b83800ee6" +
            "6f3bb1292618b6fd1c2f8b27ff88e0eb"
        )

        val bobPublic = hex(
            "de9edb7d7b7dc1b4d35b61c2ece43537" +
            "3f8343c85b78674dadfc7e146f882b4f"
        )

        val expectedSecret = hex(
            "4a5d9d5ba4ce2de1728e3bf480350f25" +
            "e07e21c947d19e3376f09b3c1e161742"
        )

        val alice = X25519PrivateKeyParameters(
            alicePrivate,
            0
        )

        val bob = X25519PrivateKeyParameters(
            bobPrivate,
            0
        )

        assertArrayEquals(
            alicePublic,
            agreement.getPublicKey(alice)
        )

        assertArrayEquals(
            bobPublic,
            agreement.getPublicKey(bob)
        )

        val aliceSecret = agreement.deriveSharedSecret(
            alice,
            bobPublic
        )

        val bobSecret = agreement.deriveSharedSecret(
            bob,
            alicePublic
        )

        try {
            assertArrayEquals(expectedSecret, aliceSecret)
            assertArrayEquals(expectedSecret, bobSecret)
            assertArrayEquals(aliceSecret, bobSecret)
        } finally {
            alicePrivate.fill(0)
            bobPrivate.fill(0)
            expectedSecret.fill(0)
            aliceSecret.fill(0)
            bobSecret.fill(0)
        }
    }
}
