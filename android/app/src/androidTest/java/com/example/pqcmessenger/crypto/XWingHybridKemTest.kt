package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPrivateKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class XWingHybridKemTest {

    private val kem = XWingHybridKem()

    private fun assertRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid input was accepted")
        } catch (_: IllegalArgumentException) {
        }
    }

    private fun assertInvalidAgreement(block: () -> Unit) {
        try {
            block()
            fail("Invalid X25519 agreement was accepted")
        } catch (_: IllegalArgumentException) {
        } catch (_: IllegalStateException) {
        }
    }

    @Test
    fun publicKeyHasCorrectSize() {
        val pair = kem.generateKeyPair()
        val publicKey = pair.public as XWingPublicKeyParameters

        assertEquals(
            1216,
            kem.encodePublicKey(publicKey).size
        )
    }

    @Test
    fun ciphertextHasCorrectSize() {
        val pair = kem.generateKeyPair()
        val result = kem.encapsulate(
            pair.public as XWingPublicKeyParameters
        )

        try {
            assertEquals(1120, result.ciphertext.size)
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun sharedSecretHasCorrectSize() {
        val pair = kem.generateKeyPair()
        val result = kem.encapsulate(
            pair.public as XWingPublicKeyParameters
        )

        try {
            assertEquals(32, result.sharedSecret.size)
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun encapsulationAndDecapsulationMatch() {
        val pair = kem.generateKeyPair()
        val result = kem.encapsulate(
            pair.public as XWingPublicKeyParameters
        )

        try {
            val recovered = kem.decapsulate(
                pair.private as XWingPrivateKeyParameters,
                result.ciphertext
            )

            try {
                assertArrayEquals(
                    result.sharedSecret,
                    recovered
                )
            } finally {
                recovered.fill(0)
            }
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun publicKeySerializationRoundTrip() {
        val pair = kem.generateKeyPair()
        val encoded = kem.encodePublicKey(
            pair.public as XWingPublicKeyParameters
        )

        val decoded = kem.decodePublicKey(encoded)

        assertArrayEquals(
            encoded,
            kem.encodePublicKey(decoded)
        )
    }

    @Test
    fun deserializedPublicKeyWorks() {
        val pair = kem.generateKeyPair()

        val decoded = kem.decodePublicKey(
            kem.encodePublicKey(
                pair.public as XWingPublicKeyParameters
            )
        )

        val result = kem.encapsulate(decoded)

        try {
            val recovered = kem.decapsulate(
                pair.private as XWingPrivateKeyParameters,
                result.ciphertext
            )

            try {
                assertArrayEquals(
                    result.sharedSecret,
                    recovered
                )
            } finally {
                recovered.fill(0)
            }
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun invalidPublicKeyLengthsRejected() {
        val sizes = listOf(
            0, 1, 32, 1184, 1215, 1217, 4096
        )

        for (size in sizes) {
            assertRejected {
                kem.decodePublicKey(ByteArray(size))
            }
        }
    }

    @Test
    fun invalidCiphertextLengthsRejected() {
        val pair = kem.generateKeyPair()
        val privateKey =
            pair.private as XWingPrivateKeyParameters

        val sizes = listOf(
            0, 1, 32, 1088, 1119, 1121, 4096
        )

        for (size in sizes) {
            assertRejected {
                kem.decapsulate(
                    privateKey,
                    ByteArray(size)
                ).fill(0)
            }
        }
    }

    private fun verifyTampering(index: Int) {
        val pair = kem.generateKeyPair()

        val result = kem.encapsulate(
            pair.public as XWingPublicKeyParameters
        )

        try {
            val modified = result.ciphertext.copyOf()

            modified[index] =
                (modified[index].toInt() xor 1).toByte()

            val recovered = kem.decapsulate(
                pair.private as XWingPrivateKeyParameters,
                modified
            )

            try {
                assertEquals(32, recovered.size)

                assertFalse(
                    result.sharedSecret.contentEquals(
                        recovered
                    )
                )
            } finally {
                recovered.fill(0)
            }
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun modifiedMlKemCiphertextChangesSecret() {
        verifyTampering(0)
    }

    @Test
    fun modifiedX25519CiphertextChangesSecret() {
        verifyTampering(1088)
    }

    @Test
    fun wrongPrivateKeyProducesDifferentSecret() {
        val first = kem.generateKeyPair()
        val second = kem.generateKeyPair()

        val result = kem.encapsulate(
            first.public as XWingPublicKeyParameters
        )

        try {
            val recovered = kem.decapsulate(
                second.private as XWingPrivateKeyParameters,
                result.ciphertext
            )

            try {
                assertFalse(
                    result.sharedSecret.contentEquals(
                        recovered
                    )
                )
            } finally {
                recovered.fill(0)
            }
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun independentEncapsulationsProduceDifferentSecrets() {
        val pair = kem.generateKeyPair()
        val publicKey =
            pair.public as XWingPublicKeyParameters

        val first = kem.encapsulate(publicKey)

        try {
            val second = kem.encapsulate(publicKey)

            try {
                assertFalse(
                    first.sharedSecret.contentEquals(
                        second.sharedSecret
                    )
                )

                assertFalse(
                    first.ciphertext.contentEquals(
                        second.ciphertext
                    )
                )
            } finally {
                second.sharedSecret.fill(0)
            }
        } finally {
            first.sharedSecret.fill(0)
        }
    }

    @Test
    fun hundredIndependentKeyPairsAreUnique() {
        val publicKeys = mutableListOf<ByteArray>()

        repeat(100) {
            val pair = kem.generateKeyPair()

            val encoded = kem.encodePublicKey(
                pair.public as XWingPublicKeyParameters
            )

            assertFalse(
                publicKeys.any {
                    it.contentEquals(encoded)
                }
            )

            publicKeys.add(encoded)
        }

        assertEquals(100, publicKeys.size)
    }

    @Test
    fun allZeroX25519PublicKeyRejected() {
        val pair = kem.generateKeyPair()

        val encoded = kem.encodePublicKey(
            pair.public as XWingPublicKeyParameters
        )

        encoded.fill(0, 1184, 1216)

        assertInvalidAgreement {
            val invalidKey = kem.decodePublicKey(encoded)

            kem.encapsulate(
                invalidKey
            ).sharedSecret.fill(0)
        }
    }

    @Test
    fun allZeroX25519CiphertextRejected() {
        val pair = kem.generateKeyPair()

        val result = kem.encapsulate(
            pair.public as XWingPublicKeyParameters
        )

        try {
            val modified = result.ciphertext.copyOf()

            modified.fill(0, 1088, 1120)

            assertInvalidAgreement {
                kem.decapsulate(
                    pair.private as XWingPrivateKeyParameters,
                    modified
                ).fill(0)
            }
        } finally {
            result.sharedSecret.fill(0)
        }
    }
}
