package com.example.pqcmessenger.crypto

import java.nio.ByteBuffer
import java.security.SecureRandom

class SessionKeyManager {

    companion object {
        private const val KEY_SIZE = 32
        private const val SALT_SIZE = 32

        private val DOMAIN =
            "PQC-Messenger-SessionKey-v1"
                .toByteArray(Charsets.UTF_8)
    }

    private val random = SecureRandom()

    data class SessionKey(
        val sessionId: String,
        val salt: ByteArray,
        val key: ByteArray
    )

    fun generateSalt(): ByteArray {
        return ByteArray(SALT_SIZE).also {
            random.nextBytes(it)
        }
    }

    fun derive(
        sessionId: String,
        sharedSecret: ByteArray,
        salt: ByteArray
    ): SessionKey {
        require(sessionId.isNotBlank())
        require(sharedSecret.size == KEY_SIZE)
        require(salt.size == SALT_SIZE)

        val sessionBytes =
            sessionId.toByteArray(Charsets.UTF_8)

        val info = ByteBuffer.allocate(
            4 + DOMAIN.size +
            4 + sessionBytes.size
        )
            .putInt(DOMAIN.size)
            .put(DOMAIN)
            .putInt(sessionBytes.size)
            .put(sessionBytes)
            .array()

        val key = HkdfSha256.deriveKey(
            sharedSecret,
            salt,
            info,
            KEY_SIZE
        )

        return SessionKey(
            sessionId = sessionId,
            salt = salt.copyOf(),
            key = key
        )
    }
}
