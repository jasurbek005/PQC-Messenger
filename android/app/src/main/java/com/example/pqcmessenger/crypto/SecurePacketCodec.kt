package com.example.pqcmessenger.crypto

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.CharBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction

object SecurePacketCodec {

    private const val MAGIC = 0x5051434D
    private const val VERSION = 1
    private const val HEADER_BYTES = 19

    const val MAX_SESSION_ID_BYTES = 128
    const val MIN_CIPHERTEXT_BYTES = 28
    const val MAX_CIPHERTEXT_BYTES = 1024 * 1024

    const val MAX_PACKET_BYTES =
        HEADER_BYTES +
        MAX_SESSION_ID_BYTES +
        MAX_CIPHERTEXT_BYTES

    private fun encodeSessionId(
        sessionId: String
    ): ByteArray {

        require(sessionId.isNotBlank())
        require(sessionId.length <= MAX_SESSION_ID_BYTES)

        val encoded = try {
            Charsets.UTF_8.newEncoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .encode(CharBuffer.wrap(sessionId))
        } catch (e: CharacterCodingException) {
            throw IllegalArgumentException(
                "Invalid session ID encoding", e
            )
        }

        require(
            encoded.remaining() in 1..MAX_SESSION_ID_BYTES
        )

        return ByteArray(encoded.remaining()).also {
            encoded.get(it)
        }
    }

    private fun decodeSessionId(
        bytes: ByteArray
    ): String? {

        val sessionId = try {
            Charsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes))
                .toString()
        } catch (_: CharacterCodingException) {
            return null
        }

        return sessionId.takeIf {
            it.isNotBlank()
        }
    }

    fun encode(
        packet: SecureMessageProcessor.Packet
    ): ByteArray {

        val sessionBytes = encodeSessionId(packet.sessionId)

        require(packet.counter >= 0)

        require(
            packet.ciphertext.size in
                MIN_CIPHERTEXT_BYTES..MAX_CIPHERTEXT_BYTES
        )

        val totalSize =
            HEADER_BYTES +
            sessionBytes.size +
            packet.ciphertext.size

        return ByteBuffer.allocate(totalSize)
            .order(ByteOrder.BIG_ENDIAN)
            .putInt(MAGIC)
            .put(VERSION.toByte())
            .putShort(sessionBytes.size.toShort())
            .put(sessionBytes)
            .putLong(packet.counter)
            .putInt(packet.ciphertext.size)
            .put(packet.ciphertext)
            .array()
    }

    fun decode(
        encoded: ByteArray
    ): SecureMessageProcessor.Packet? {

        val minimumSize =
            HEADER_BYTES + 1 + MIN_CIPHERTEXT_BYTES

        if (encoded.size !in minimumSize..MAX_PACKET_BYTES) {
            return null
        }

        val buffer = ByteBuffer.wrap(encoded)
            .order(ByteOrder.BIG_ENDIAN)

        if (buffer.int != MAGIC) {
            return null
        }

        if (buffer.get().toInt() != VERSION) {
            return null
        }

        val sessionLength =
            buffer.short.toInt() and 0xFFFF

        if (sessionLength !in 1..MAX_SESSION_ID_BYTES) {
            return null
        }

        if (buffer.remaining() <
            sessionLength + 8 + 4 + MIN_CIPHERTEXT_BYTES) {
            return null
        }

        val sessionBytes = ByteArray(sessionLength)

        buffer.get(sessionBytes)

        val sessionId =
            decodeSessionId(sessionBytes) ?: return null

        val counter = buffer.long

        if (counter < 0) {
            return null
        }

        val ciphertextLength = buffer.int

        if (ciphertextLength !in
            MIN_CIPHERTEXT_BYTES..MAX_CIPHERTEXT_BYTES) {
            return null
        }

        if (buffer.remaining() != ciphertextLength) {
            return null
        }

        val ciphertext = ByteArray(ciphertextLength)

        buffer.get(ciphertext)

        return SecureMessageProcessor.Packet(
            sessionId = sessionId,
            counter = counter,
            ciphertext = ciphertext
        )
    }
}
