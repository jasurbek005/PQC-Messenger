package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class HkdfSha256Test {

    private fun hex(value: String): ByteArray {
        require(value.length % 2 == 0)
        return value.chunked(2)
            .map { it.toInt(16).toByte() }
            .toByteArray()
    }

    @Test
    fun rfc5869TestCase1() {
        val ikm = ByteArray(22) { 0x0b.toByte() }

        val salt = hex(
            "000102030405060708090a0b0c"
        )

        val info = hex(
            "f0f1f2f3f4f5f6f7f8f9"
        )

        val expected = hex(
            "3cb25f25faacd57a90434f64d0362f2a" +
            "2d2d0a90cf1a5a4c5db02d56ecc4c5bf" +
            "34007208d5b887185865"
        )

        val actual = HkdfSha256.deriveKey(
            ikm, salt, info, 42
        )

        assertArrayEquals(expected, actual)
    }

    @Test
    fun sameInputsProduceSameKey() {
        val ikm = ByteArray(32) { it.toByte() }
        val salt = ByteArray(32) { 7 }
        val info = "PQC-Messenger-v1".toByteArray()

        val first = HkdfSha256.deriveKey(ikm, salt, info)
        val second = HkdfSha256.deriveKey(ikm, salt, info)

        assertEquals(32, first.size)
        assertArrayEquals(first, second)
    }

    @Test
    fun differentInfoProducesDifferentKeys() {
        val ikm = ByteArray(32) { it.toByte() }
        val salt = ByteArray(32) { 7 }

        val first = HkdfSha256.deriveKey(
            ikm, salt, "session-A".toByteArray()
        )

        val second = HkdfSha256.deriveKey(
            ikm, salt, "session-B".toByteArray()
        )

        assertFalse(first.contentEquals(second))
    }
}
