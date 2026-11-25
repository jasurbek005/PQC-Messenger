package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.data.ReplayStateDao
import java.nio.ByteBuffer
import javax.crypto.AEADBadTagException

class PersistentSecureMessageProcessor(
    private val replayDao: ReplayStateDao,
    private val encryption: SessionEncryption = SessionEncryption()
) {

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

    suspend fun decrypt(
        key: ByteArray,
        packet: SecureMessageProcessor.Packet
    ): ByteArray? {
        val aad = buildAad(
            packet.sessionId,
            packet.counter
        )

        val plaintext = try {
            encryption.decrypt(
                key,
                packet.ciphertext,
                aad
            )
        } catch (e: AEADBadTagException) {
            return null
        }

        val accepted = replayDao.acceptCounter(
            packet.sessionId,
            packet.counter
        )

        return if (accepted) plaintext else null
    }
}
