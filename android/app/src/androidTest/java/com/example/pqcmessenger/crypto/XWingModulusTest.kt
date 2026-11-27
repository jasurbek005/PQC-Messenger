package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class XWingModulusTest {

    private val kem = XWingHybridKem()

    private fun validPublicKey(): ByteArray {
        return kem.encodePublicKey(
            kem.generateKeyPair().public
                as XWingPublicKeyParameters
        )
    }

    private fun setCoefficient(
        encoded: ByteArray,
        index: Int,
        value: Int
    ): ByteArray {

        require(encoded.size == 1216)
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

        assertArrayEquals(
            encoded.copyOfRange(1184, 1216),
            result.copyOfRange(1184, 1216)
        )

        return result
    }

    private fun assertRejected(encoded: ByteArray) {

        try {
            kem.decodePublicKey(encoded)
            fail("Noncanonical X-Wing key accepted")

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

            val decoded = kem.decodePublicKey(modified)

            assertArrayEquals(
                modified,
                kem.encodePublicKey(decoded)
            )

            val result = kem.encapsulate(decoded)

            try {
                assertEquals(
                    1120, result.ciphertext.size
                )

                assertEquals(
                    32, result.sharedSecret.size
                )

            } finally {
                result.sharedSecret.fill(0)
            }
        }
    }

    private fun rejectEveryPosition(value: Int) {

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
        rejectEveryPosition(3329)
    }

    @Test
    fun coefficient4095RejectedAtEveryPosition() {
        rejectEveryPosition(4095)
    }

    @Test
    fun publicKeyOwnsInputAndOutputArrays() {

        val input = validPublicKey()
        val expected = input.copyOf()

        val decoded = kem.decodePublicKey(input)

        input.fill(0)

        assertArrayEquals(
            expected,
            kem.encodePublicKey(decoded)
        )

        val exported = kem.encodePublicKey(decoded)
        exported.fill(0)

        assertArrayEquals(
            expected,
            kem.encodePublicKey(decoded)
        )
    }
}
