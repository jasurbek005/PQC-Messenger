package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.crypto.AsymmetricCipherKeyPair
import org.bouncycastle.pqc.crypto.mldsa.MLDSAParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyGenerationParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyPairGenerator
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.security.SecureRandom

@RunWith(AndroidJUnit4::class)
class MlDsa65IdentityTest {

    private val identity = MlDsa65Identity()

    private val message =
        "PQC Messenger ML-DSA-65 Identity Test".toByteArray()

    private fun generatePair(
        parameters: MLDSAParameters = MLDSAParameters.ml_dsa_65
    ): AsymmetricCipherKeyPair {
        val generator = MLDSAKeyPairGenerator()
        generator.init(
            MLDSAKeyGenerationParameters(
                SecureRandom(),
                parameters
            )
        )
        return generator.generateKeyPair()
    }

    private fun publicKey(
        pair: AsymmetricCipherKeyPair
    ): MLDSAPublicKeyParameters {
        return pair.public as MLDSAPublicKeyParameters
    }

    private fun privateKey(
        pair: AsymmetricCipherKeyPair
    ): MLDSAPrivateKeyParameters {
        return pair.private as MLDSAPrivateKeyParameters
    }

    private fun assertRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid input was accepted")
        } catch (_: IllegalArgumentException) {
            // Expected rejection.
        }
    }

    @Test
    fun publicKeyHasCorrectSize() {
        val pair = identity.generateKeyPair()
        assertEquals(
            1952,
            identity.encodePublicKey(publicKey(pair)).size
        )
    }

    @Test
    fun privateSeedHasCorrectSize() {
        val pair = identity.generateKeyPair()
        val seed = requireNotNull(privateKey(pair).seed)

        try {
            assertEquals(32, seed.size)
        } finally {
            seed.fill(0)
        }
    }

    @Test
    fun expandedPrivateKeyHasCorrectSize() {
        val pair = identity.generateKeyPair()
        val expanded = privateKey(pair).encoded

        try {
            assertEquals(4032, expanded.size)
        } finally {
            expanded.fill(0)
        }
    }

    @Test
    fun signatureHasCorrectSize() {
        val pair = identity.generateKeyPair()

        val signature = identity.sign(
            privateKey(pair),
            message
        )

        assertEquals(3309, signature.size)
    }

    @Test
    fun validSignatureIsAccepted() {
        val pair = identity.generateKeyPair()

        val signature = identity.sign(
            privateKey(pair),
            message
        )

        assertTrue(
            identity.verify(
                publicKey(pair),
                message,
                signature
            )
        )
    }

    @Test
    fun emptyMessageCanBeSigned() {
        val pair = identity.generateKeyPair()
        val empty = ByteArray(0)

        val signature = identity.sign(
            privateKey(pair),
            empty
        )

        assertTrue(
            identity.verify(
                publicKey(pair),
                empty,
                signature
            )
        )
    }

    @Test
    fun modifiedMessageIsRejected() {
        val pair = identity.generateKeyPair()

        val signature = identity.sign(
            privateKey(pair),
            message
        )

        val modified = message.copyOf()
        modified[0] = (modified[0].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                publicKey(pair),
                modified,
                signature
            )
        )
    }

    @Test
    fun modifiedSignatureIsRejected() {
        val pair = identity.generateKeyPair()

        val signature = identity.sign(
            privateKey(pair),
            message
        )

        for (index in listOf(0, signature.size / 2, signature.lastIndex)) {
            val modified = signature.copyOf()

            modified[index] =
                (modified[index].toInt() xor 1).toByte()

            assertFalse(
                identity.verify(
                    publicKey(pair),
                    message,
                    modified
                )
            )
        }
    }

    @Test
    fun wrongPublicKeyIsRejected() {
        val first = identity.generateKeyPair()
        val second = identity.generateKeyPair()

        val signature = identity.sign(
            privateKey(first),
            message
        )

        assertFalse(
            identity.verify(
                publicKey(second),
                message,
                signature
            )
        )
    }

    @Test
    fun publicKeySerializationRoundTrip() {
        val pair = identity.generateKeyPair()

        val encoded = identity.encodePublicKey(
            publicKey(pair)
        )

        val decoded = identity.decodePublicKey(encoded)

        assertArrayEquals(
            encoded,
            identity.encodePublicKey(decoded)
        )

        val signature = identity.sign(
            privateKey(pair),
            message
        )

        assertTrue(
            identity.verify(
                decoded,
                message,
                signature
            )
        )
    }

    @Test
    fun invalidPublicKeyLengthsAreRejected() {
        for (size in listOf(0, 1, 32, 1312, 1951, 1953, 2592, 4096)) {
            assertRejected {
                identity.decodePublicKey(ByteArray(size))
            }
        }
    }

    @Test
    fun invalidSignatureLengthsAreRejected() {
        val pair = identity.generateKeyPair()

        for (size in listOf(0, 1, 64, 2420, 3308, 3310, 4627, 8192)) {
            assertFalse(
                identity.verify(
                    publicKey(pair),
                    message,
                    ByteArray(size)
                )
            )
        }
    }

    @Test
    fun mlDsa44PublicKeyIsRejected() {
        val wrong = generatePair(MLDSAParameters.ml_dsa_44)

        assertRejected {
            identity.encodePublicKey(publicKey(wrong))
        }

        assertFalse(
            identity.verify(
                publicKey(wrong),
                message,
                ByteArray(3309)
            )
        )
    }

    @Test
    fun mlDsa87PublicKeyIsRejected() {
        val wrong = generatePair(MLDSAParameters.ml_dsa_87)

        assertRejected {
            identity.encodePublicKey(publicKey(wrong))
        }

        assertFalse(
            identity.verify(
                publicKey(wrong),
                message,
                ByteArray(3309)
            )
        )
    }

    @Test
    fun mlDsa44PrivateKeyIsRejected() {
        val wrong = generatePair(MLDSAParameters.ml_dsa_44)

        assertRejected {
            identity.sign(privateKey(wrong), message)
        }
    }

    @Test
    fun mlDsa87PrivateKeyIsRejected() {
        val wrong = generatePair(MLDSAParameters.ml_dsa_87)

        assertRejected {
            identity.sign(privateKey(wrong), message)
        }
    }

    @Test
    fun randomizedSignaturesAreDistinctAndValid() {
        val pair = identity.generateKeyPair()

        val first = identity.sign(
            privateKey(pair),
            message
        )

        val second = identity.sign(
            privateKey(pair),
            message
        )

        assertFalse(first.contentEquals(second))

        assertTrue(
            identity.verify(publicKey(pair), message, first)
        )

        assertTrue(
            identity.verify(publicKey(pair), message, second)
        )
    }

    @Test
    fun hundredIndependentKeyPairsAreUnique() {
        val keys = mutableSetOf<List<Byte>>()

        repeat(100) {
            val pair = identity.generateKeyPair()

            val encoded = identity.encodePublicKey(
                publicKey(pair)
            )

            assertTrue(keys.add(encoded.toList()))
        }

        assertEquals(100, keys.size)
    }

    @Test
    fun allZeroSignatureIsRejected() {
        val pair = identity.generateKeyPair()

        assertFalse(
            identity.verify(
                publicKey(pair),
                message,
                ByteArray(3309)
            )
        )
    }

    @Test
    fun prehashParametersAreRejected() {
        val wrong = generatePair(
            MLDSAParameters.ml_dsa_65_with_sha512
        )

        assertRejected {
            identity.encodePublicKey(publicKey(wrong))
        }

        assertRejected {
            identity.sign(privateKey(wrong), message)
        }

        assertFalse(
            identity.verify(
                publicKey(wrong),
                message,
                ByteArray(3309)
            )
        )
    }
}
