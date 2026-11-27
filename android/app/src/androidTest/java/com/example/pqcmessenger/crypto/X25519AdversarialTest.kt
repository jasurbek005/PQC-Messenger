package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPrivateKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class X25519AdversarialTest {

    private val agreement = X25519KeyAgreement()
    private val kem = XWingHybridKem()

    private fun hex(value: String): ByteArray {
        return value.chunked(2)
            .map { it.toInt(16).toByte() }
            .toByteArray()
    }

    private fun additionalLowOrderKeys(): List<ByteArray> {
        return listOf(
            hex(
                "e0eb7a7c3b41b8ae1656e3faf19fc46a" +
                "da098deb9c32b1fd866205165f49b800"
            ),
            hex(
                "5f9c95bca3508c24b1d0b1559c83ef5b" +
                "04445cc4581c8e86d8224eddd09f1157"
            )
        )
    }

    private fun lowOrderKeys(): List<ByteArray> {
        return listOf(
            ByteArray(32),
            hex("01" + "00".repeat(31)),
            hex("ec" + "ff".repeat(30) + "7f"),
            hex("ed" + "ff".repeat(30) + "7f"),
            hex("ee" + "ff".repeat(30) + "7f")
        ) + additionalLowOrderKeys()
    }

    private fun highBitAlias(
        input: ByteArray
    ): ByteArray {

        require(input.size == 32)

        return input.copyOf().apply {
            this[31] =
                (this[31].toInt() or 0x80).toByte()
        }
    }

    private fun assertAgreementRejected(
        block: () -> Unit
    ) {

        try {
            block()
            fail("Low-order agreement was accepted")

        } catch (e: IllegalStateException) {

            assertEquals(
                "X25519 agreement failed",
                e.message
            )
        }
    }

    private fun rejectXWingPublicKeys(
        keys: List<ByteArray>
    ) {

        val pair = kem.generateKeyPair()

        val original = kem.encodePublicKey(
            pair.public as XWingPublicKeyParameters
        )

        for (key in keys) {

            val modified = original.copyOf()

            key.copyInto(modified, 1184)

            assertArrayEquals(
                original.copyOfRange(0, 1184),
                modified.copyOfRange(0, 1184)
            )

            val decoded = kem.decodePublicKey(modified)

            assertAgreementRejected {
                kem.encapsulate(decoded)
                    .sharedSecret.fill(0)
            }
        }
    }

    private fun rejectXWingCiphertexts(
        keys: List<ByteArray>
    ) {

        val pair = kem.generateKeyPair()

        val result = kem.encapsulate(
            pair.public as XWingPublicKeyParameters
        )

        try {
            for (key in keys) {

                val modified =
                    result.ciphertext.copyOf()

                key.copyInto(modified, 1088)

                assertArrayEquals(
                    result.ciphertext.copyOfRange(0, 1088),
                    modified.copyOfRange(0, 1088)
                )

                assertAgreementRejected {
                    kem.decapsulate(
                        pair.private as XWingPrivateKeyParameters,
                        modified
                    ).fill(0)
                }
            }

        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun additionalLowOrderPointsRejected() {

        repeat(8) {

            val privateKey =
                agreement.generatePrivateKey()

            for (key in additionalLowOrderKeys()) {

                assertAgreementRejected {
                    agreement.deriveSharedSecret(
                        privateKey, key
                    ).fill(0)
                }
            }
        }
    }

    @Test
    fun highBitLowOrderAliasesRejected() {

        val privateKey =
            agreement.generatePrivateKey()

        for (key in lowOrderKeys()) {

            assertAgreementRejected {
                agreement.deriveSharedSecret(
                    privateKey,
                    highBitAlias(key)
                ).fill(0)
            }
        }
    }

    @Test
    fun validHighBitAliasProducesSameSecret() {

        val alice = agreement.generatePrivateKey()
        val bob = agreement.generatePrivateKey()

        val publicKey = agreement.getPublicKey(bob)

        val first = agreement.deriveSharedSecret(
            alice, publicKey
        )

        try {
            val second = agreement.deriveSharedSecret(
                alice,
                highBitAlias(publicKey)
            )

            try {
                assertArrayEquals(first, second)
            } finally {
                second.fill(0)
            }

        } finally {
            first.fill(0)
        }
    }

    @Test
    fun xWingLowOrderPublicKeysRejected() {
        rejectXWingPublicKeys(lowOrderKeys())
    }

    @Test
    fun xWingLowOrderCiphertextsRejected() {
        rejectXWingCiphertexts(lowOrderKeys())
    }

    @Test
    fun xWingHighBitPublicKeyAliasesRejected() {
        rejectXWingPublicKeys(
            lowOrderKeys().map { highBitAlias(it) }
        )
    }

    @Test
    fun xWingHighBitCiphertextAliasesRejected() {
        rejectXWingCiphertexts(
            lowOrderKeys().map { highBitAlias(it) }
        )
    }

    @Test
    fun publicKeyImportDoesNotGuaranteeValidAgreement() {

        val pair = kem.generateKeyPair()

        val encoded = kem.encodePublicKey(
            pair.public as XWingPublicKeyParameters
        )

        encoded.fill(0, 1184, 1216)

        val decoded = kem.decodePublicKey(encoded)

        assertArrayEquals(
            encoded,
            kem.encodePublicKey(decoded)
        )

        assertAgreementRejected {
            kem.encapsulate(decoded)
                .sharedSecret.fill(0)
        }
    }

    @Test
    fun validAgreementWorksAfterRejection() {

        val alice = agreement.generatePrivateKey()
        val bob = agreement.generatePrivateKey()

        assertAgreementRejected {
            agreement.deriveSharedSecret(
                alice, ByteArray(32)
            ).fill(0)
        }

        val first = agreement.deriveSharedSecret(
            alice, agreement.getPublicKey(bob)
        )

        try {
            val second = agreement.deriveSharedSecret(
                bob, agreement.getPublicKey(alice)
            )

            try {
                assertArrayEquals(first, second)
                assertFalse(first.all { it == 0.toByte() })
            } finally {
                second.fill(0)
            }

        } finally {
            first.fill(0)
        }
    }

    @Test
    fun xWingValidRoundTripWorksAfterRejection() {

        val pair = kem.generateKeyPair()

        val publicKey =
            pair.public as XWingPublicKeyParameters

        val privateKey =
            pair.private as XWingPrivateKeyParameters

        val result = kem.encapsulate(publicKey)

        try {
            val modified = result.ciphertext.copyOf()

            modified.fill(0, 1088, 1120)

            assertAgreementRejected {
                kem.decapsulate(
                    privateKey, modified
                ).fill(0)
            }

            val recovered = kem.decapsulate(
                privateKey, result.ciphertext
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
}
