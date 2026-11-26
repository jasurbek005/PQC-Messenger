package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.crypto.AsymmetricCipherKeyPair
import org.bouncycastle.pqc.crypto.mlkem.MLKEMKeyGenerationParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMKeyPairGenerator
import org.bouncycastle.pqc.crypto.mlkem.MLKEMParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.security.SecureRandom

@RunWith(AndroidJUnit4::class)
class MlKem768SecurityTest {

    private val kem = MlKem768()

    private fun generateKeyPair(
        parameters: MLKEMParameters
    ): AsymmetricCipherKeyPair {

        val generator = MLKEMKeyPairGenerator()

        generator.init(
            MLKEMKeyGenerationParameters(
                SecureRandom(),
                parameters
            )
        )

        return generator.generateKeyPair()
    }

    private fun assertRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid input was accepted")
        } catch (_: IllegalArgumentException) {
        }
    }

    @Test
    fun publicKeyHasCorrectSize() {

        val pair = kem.generateKeyPair()

        val publicKey =
            pair.public as MLKEMPublicKeyParameters

        assertEquals(1184, publicKey.encoded.size)
    }

    @Test
    fun ciphertextHasCorrectSize() {

        val pair = kem.generateKeyPair()

        val result = kem.encapsulate(
            pair.public as MLKEMPublicKeyParameters
        )

        try {
            assertEquals(1088, result.ciphertext.size)
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun sharedSecretHasCorrectSize() {

        val pair = kem.generateKeyPair()

        val result = kem.encapsulate(
            pair.public as MLKEMPublicKeyParameters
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
            pair.public as MLKEMPublicKeyParameters
        )

        try {
            val recovered = kem.decapsulate(
                pair.private as MLKEMPrivateKeyParameters,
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
    fun mlKem512PublicKeyRejected() {

        val pair = generateKeyPair(
            MLKEMParameters.ml_kem_512
        )

        assertRejected {
            kem.encapsulate(
                pair.public as MLKEMPublicKeyParameters
            ).sharedSecret.fill(0)
        }
    }

    @Test
    fun mlKem1024PublicKeyRejected() {

        val pair = generateKeyPair(
            MLKEMParameters.ml_kem_1024
        )

        assertRejected {
            kem.encapsulate(
                pair.public as MLKEMPublicKeyParameters
            ).sharedSecret.fill(0)
        }
    }

    @Test
    fun mlKem512PrivateKeyRejected() {

        val pair = generateKeyPair(
            MLKEMParameters.ml_kem_512
        )

        assertRejected {
            kem.decapsulate(
                pair.private as MLKEMPrivateKeyParameters,
                ByteArray(1088)
            ).fill(0)
        }
    }

    @Test
    fun mlKem1024PrivateKeyRejected() {

        val pair = generateKeyPair(
            MLKEMParameters.ml_kem_1024
        )

        assertRejected {
            kem.decapsulate(
                pair.private as MLKEMPrivateKeyParameters,
                ByteArray(1088)
            ).fill(0)
        }
    }

    @Test
    fun invalidCiphertextLengthsRejected() {

        val pair = kem.generateKeyPair()

        val privateKey =
            pair.private as MLKEMPrivateKeyParameters

        val invalidSizes = intArrayOf(
            0, 1, 32, 768, 1087,
            1089, 1568, 4096
        )

        for (size in invalidSizes) {
            assertRejected {
                kem.decapsulate(
                    privateKey,
                    ByteArray(size)
                ).fill(0)
            }
        }
    }

    @Test
    fun modifiedCiphertextProducesDifferentSecret() {

        val pair = kem.generateKeyPair()

        val result = kem.encapsulate(
            pair.public as MLKEMPublicKeyParameters
        )

        try {
            val modified = result.ciphertext.copyOf()

            modified[0] =
                (modified[0].toInt() xor 1).toByte()

            val recovered = kem.decapsulate(
                pair.private as MLKEMPrivateKeyParameters,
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
}
