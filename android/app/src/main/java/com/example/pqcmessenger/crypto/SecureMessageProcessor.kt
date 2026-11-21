package com.example.pqcmessenger.crypto

import java.nio.ByteBuffer

class SecureMessageProcessor(
    private val encryption: SessionEncryption = SessionEncryption(),
    private val replay: ReplayProtector = ReplayProtector()
) {
    data class Packet(
        val sessionId: String,
        val counter: Long,
        val ciphertext: ByteArray
    )

    private fun buildAad(
        sessionId: String,
        counter: Long
    ): ByteArray {
        require(sessionId.isNotBlank())
        require(counter >= 0)

        val sessionBytes = sessionId.toByteArray(Charsets.UTF_8)

        return ByteBuffer.allocate(4 + sessionBytes.size + 8)
            .putInt(sessionBytes.size)
            .put(sessionBytes)
            .putLong(counter)
            .array()
    }

    fun encrypt(
        key: ByteArray,
        sessionId: String,
        counter: Long,
        plaintext: ByteArray
    ): Packet {
        val aad = buildAad(sessionId, counter)
        val ciphertext = encryption.encrypt(key, plaintext, aad)

        return Packet(sessionId, counter, ciphertext)
    }

    @Synchronized
    fun decrypt(
        key: ByteArray,
        packet: Packet
    ): ByteArray? {
        val aad = buildAad(packet.sessionId, packet.counter)

        if (!replay.isFresh(packet.sessionId, packet.counter)) {
            return null
        }

        val plaintext = encryption.decrypt(
            key,
            packet.ciphertext,
            aad
        )

        if (!replay.accept(packet.sessionId, packet.counter)) {
            return null
        }

        return plaintext
    }
}
