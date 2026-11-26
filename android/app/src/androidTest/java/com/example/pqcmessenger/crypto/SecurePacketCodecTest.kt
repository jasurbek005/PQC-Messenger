package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SecurePacketCodecTest {

    private fun packet(
        sessionId: String = "test-session",
        counter: Long = 42L,
        size: Int = 64
    ): SecureMessageProcessor.Packet {

        return SecureMessageProcessor.Packet(
            sessionId = sessionId,
            counter = counter,
            ciphertext = ByteArray(size) {
                (it % 256).toByte()
            }
        )
    }

    private fun assertRoundTrip(
        original: SecureMessageProcessor.Packet
    ) {

        val encoded = SecurePacketCodec.encode(original)

        val decoded = SecurePacketCodec.decode(encoded)

        assertNotNull(decoded)

        val result = requireNotNull(decoded)

        assertEquals(original.sessionId, result.sessionId)
        assertEquals(original.counter, result.counter)
        assertArrayEquals(
            original.ciphertext,
            result.ciphertext
        )
    }

    @Test
    fun packetRoundTripPreservesAllFields() {
        assertRoundTrip(packet())
    }

    @Test
    fun binaryFormatMatchesProtocolVersionOne() {

        val original = packet(
            sessionId = "A",
            counter = 42L,
            size = 28
        )

        val encoded = SecurePacketCodec.encode(original)

        val expectedHeader = byteArrayOf(
            0x50, 0x51, 0x43, 0x4D,
            0x01,
            0x00, 0x01,
            0x41,
            0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x2A,
            0x00, 0x00, 0x00, 0x1C
        )

        assertArrayEquals(
            expectedHeader + original.ciphertext,
            encoded
        )
    }

    @Test
    fun unicodeSessionIdRoundTrip() {
        assertRoundTrip(
            packet(sessionId = "O‘zbekiston-🔐")
        )
    }

    @Test
    fun minimumPacketRoundTrip() {

        val original = packet(
            sessionId = "A",
            counter = 0L,
            size = 28
        )

        val encoded = SecurePacketCodec.encode(original)

        assertEquals(48, encoded.size)

        assertRoundTrip(original)
    }

    @Test
    fun maximumPacketRoundTrip() {

        val original = packet(
            sessionId = "A".repeat(128),
            size = 1024 * 1024
        )

        val encoded = SecurePacketCodec.encode(original)

        assertEquals(
            SecurePacketCodec.MAX_PACKET_BYTES,
            encoded.size
        )

        assertRoundTrip(original)
    }

    @Test
    fun maximumCounterRoundTrip() {
        assertRoundTrip(
            packet(counter = Long.MAX_VALUE)
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun emptySessionIdRejected() {
        SecurePacketCodec.encode(
            packet(sessionId = "")
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun blankSessionIdRejected() {
        SecurePacketCodec.encode(
            packet(sessionId = "   ")
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun oversizedSessionIdRejected() {
        SecurePacketCodec.encode(
            packet(sessionId = "A".repeat(129))
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun negativeCounterRejected() {
        SecurePacketCodec.encode(
            packet(counter = -1L)
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun shortCiphertextRejected() {
        SecurePacketCodec.encode(
            packet(size = 27)
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun oversizedCiphertextRejected() {
        SecurePacketCodec.encode(
            packet(size = 1024 * 1024 + 1)
        )
    }
}
