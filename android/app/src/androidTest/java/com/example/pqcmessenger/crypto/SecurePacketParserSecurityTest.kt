package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.nio.ByteBuffer
import java.util.Random

@RunWith(AndroidJUnit4::class)
class SecurePacketParserSecurityTest {

    private fun validPacket(): ByteArray {
        return SecurePacketCodec.encode(
            SecureMessageProcessor.Packet(
                sessionId = "A",
                counter = 42L,
                ciphertext = ByteArray(64) {
                    it.toByte()
                }
            )
        )
    }

    @Test
    fun invalidMagicRejected() {
        val data = validPacket()
        data[0] = 0
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun unsupportedVersionRejected() {
        val data = validPacket()
        data[4] = 2
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun zeroSessionLengthRejected() {
        val data = validPacket()
        ByteBuffer.wrap(data).putShort(5, 0.toShort())
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun oversizedSessionLengthRejected() {
        val data = validPacket()
        ByteBuffer.wrap(data).putShort(5, 129.toShort())
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun invalidUtf8Rejected() {
        val data = validPacket()
        data[7] = 0xFF.toByte()
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun blankSessionIdRejected() {
        val data = validPacket()
        data[7] = 0x20
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun negativeCounterRejected() {
        val data = validPacket()
        ByteBuffer.wrap(data).putLong(8, -1L)
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun negativeCiphertextLengthRejected() {
        val data = validPacket()
        ByteBuffer.wrap(data).putInt(16, -1)
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun shortCiphertextLengthRejected() {
        val data = validPacket()
        ByteBuffer.wrap(data).putInt(16, 27)
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun oversizedCiphertextLengthRejected() {
        val data = validPacket()
        ByteBuffer.wrap(data).putInt(
            16,
            SecurePacketCodec.MAX_CIPHERTEXT_BYTES + 1
        )
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun everyTruncatedPacketRejected() {
        val data = validPacket()

        for (length in 0 until data.size) {
            assertNull(
                "Truncated packet length: $length",
                SecurePacketCodec.decode(
                    data.copyOf(length)
                )
            )
        }
    }

    @Test
    fun trailingBytesRejected() {
        val data = validPacket() + byteArrayOf(1, 2, 3)
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun emptyPacketRejected() {
        assertNull(
            SecurePacketCodec.decode(ByteArray(0))
        )
    }

    @Test
    fun oversizedPacketRejected() {
        val data = ByteArray(
            SecurePacketCodec.MAX_PACKET_BYTES + 1
        )
        assertNull(SecurePacketCodec.decode(data))
    }

    @Test
    fun randomMalformedPacketsRejected() {
        val random = Random(20261126L)

        repeat(10000) {
            val data = ByteArray(random.nextInt(2048))
            random.nextBytes(data)

            if (data.isNotEmpty()) {
                data[0] = 0
            }

            assertNull(SecurePacketCodec.decode(data))
        }
    }

    @Test
    fun utf8ByteLimitEnforced() {
        val valid = SecureMessageProcessor.Packet(
            sessionId = "é".repeat(64),
            counter = 0L,
            ciphertext = ByteArray(28)
        )

        assertNotNull(
            SecurePacketCodec.decode(
                SecurePacketCodec.encode(valid)
            )
        )

        val invalid = valid.copy(
            sessionId = "é".repeat(65)
        )

        try {
            SecurePacketCodec.encode(invalid)
            fail("Oversized UTF-8 session ID accepted")
        } catch (_: IllegalArgumentException) {
        }
    }

    @Test(expected = IllegalArgumentException::class)
    fun malformedUnicodeRejected() {
        SecurePacketCodec.encode(
            SecureMessageProcessor.Packet(
                sessionId = "\uD800",
                counter = 0L,
                ciphertext = ByteArray(28)
            )
        )
    }

    @Test
    fun integerMaxLengthRejected() {
        val data = validPacket()
        ByteBuffer.wrap(data).putInt(16, Int.MAX_VALUE)
        assertNull(SecurePacketCodec.decode(data))
    }
}
