package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.mlkem.MLKEMParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MlKem768ModulusTest {

    private val kem = MlKem768()

    private fun validPublicKey(): ByteArray {
        return (
            kem.generateKeyPair().public
                as MLKEMPublicKeyParameters
        ).encoded
    }

    private fun decode(
        encoded: ByteArray
    ): MLKEMPublicKeyParameters {
        return MLKEMPublicKeyParameters(
            MLKEMParameters.ml_kem_768,
            encoded
        )
    }

    private fun setCoefficient(
        encoded: ByteArray,
        index: Int,
        value: Int
    ): ByteArray {

        require(encoded.size == 1184)
        require(index in 0 until 768)
        require(value in 0..4095)

        val result = encoded.copyOf()
        val offset = (index / 2) * 3

        if (index % 2 == 0) {

            result[offset] = value.toByte()

            result[offset + 1] = (
                (result[offset + 1].toInt() and 0xF0)
                    or ((value shr 8) and 0x0F)
            ).toByte()

        } else {

            result[offset + 1] = (
                (result[offset + 1].toInt() and 0x0F)
                    or ((value and 0x0F) shl 4)
            ).toByte()

            result[offset + 2] =
                (value shr 4).toByte()
        }

        return result
    }

    private fun assertRejected(
        encoded: ByteArray
    ) {
        try {
            decode(encoded)
            fail("Noncanonical public key accepted")
        } catch (e: IllegalArgumentException) {
            assertTrue(
                e.message.orEmpty()
                    .contains("Modulus", ignoreCase = true)
            )
        }
    }

    private fun assertAccepted(value: Int) {

        val original = validPublicKey()

        for (index in intArrayOf(
            0, 1, 255, 256, 511, 512, 767
        )) {
            val modified = setCoefficient(
                original, index, value
            )

            assertArrayEquals(
                modified,
                decode(modified).encoded
            )
        }
    }

    private fun rejectAtEveryPosition(value: Int) {

        val original = validPublicKey()

        for (index in 0 until 768) {
            assertRejected(
                setCoefficient(
                    original, index, value
                )
            )
        }
    }

    @Test
    fun coefficientZeroAccepted() {
        assertAccepted(0)
    }

    @Test
    fun coefficient3328Accepted() {
        assertAccepted(3328)
    }

    @Test
    fun coefficient3329Rejected() {
        assertRejected(
            setCoefficient(validPublicKey(), 0, 3329)
        )
    }

    @Test
    fun coefficient3330Rejected() {
        assertRejected(
            setCoefficient(validPublicKey(), 1, 3330)
        )
    }

    @Test
    fun coefficient4095Rejected() {
        assertRejected(
            setCoefficient(validPublicKey(), 767, 4095)
        )
    }

    @Test
    fun coefficient3329RejectedAtEveryPosition() {
        rejectAtEveryPosition(3329)
    }

    @Test
    fun coefficient4095RejectedAtEveryPosition() {
        rejectAtEveryPosition(4095)
    }

    @Test
    fun publicKeyOwnsInputAndOutputArrays() {

        val input = validPublicKey()
        val expected = input.copyOf()

        val decoded = decode(input)

        input.fill(0)

        assertArrayEquals(
            expected,
            decoded.encoded
        )

        val exported = decoded.encoded
        exported.fill(0)

        assertArrayEquals(
            expected,
            decoded.encoded
        )
    }
}
