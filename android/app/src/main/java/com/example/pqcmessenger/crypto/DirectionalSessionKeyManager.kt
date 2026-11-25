package com.example.pqcmessenger.crypto

import java.nio.ByteBuffer

class DirectionalSessionKeyManager {

    companion object {
        private const val KEY_SIZE = 32
        private const val SALT_SIZE = 32

        private val DOMAIN =
            "PQC-Messenger-DirectionalKeys-v1"
                .toByteArray(Charsets.UTF_8)
    }

    enum class Role {
        INITIATOR,
        RESPONDER
    }

    data class DirectionalKeys(
        val sessionId: String,
        val role: Role,
        val sendKey: ByteArray,
        val receiveKey: ByteArray
    )

    private fun deriveKey(
        sessionId: String,
        sharedSecret: ByteArray,
        salt: ByteArray,
        direction: String
    ): ByteArray {

        val sessionBytes =
            sessionId.toByteArray(Charsets.UTF_8)

        val directionBytes =
            direction.toByteArray(Charsets.UTF_8)

        val info = ByteBuffer.allocate(
            4 + DOMAIN.size +
            4 + sessionBytes.size +
            4 + directionBytes.size
        )
            .putInt(DOMAIN.size)
            .put(DOMAIN)
            .putInt(sessionBytes.size)
            .put(sessionBytes)
            .putInt(directionBytes.size)
            .put(directionBytes)
            .array()

        return HkdfSha256.deriveKey(
            sharedSecret,
            salt,
            info,
            KEY_SIZE
        )
    }

    fun derive(
        sessionId: String,
        sharedSecret: ByteArray,
        salt: ByteArray,
        role: Role
    ): DirectionalKeys {

        require(sessionId.isNotBlank())
        require(sharedSecret.size == KEY_SIZE)
        require(salt.size == SALT_SIZE)

        val initiatorToResponder = deriveKey(
            sessionId,
            sharedSecret,
            salt,
            "initiator-to-responder"
        )

        val responderToInitiator = deriveKey(
            sessionId,
            sharedSecret,
            salt,
            "responder-to-initiator"
        )

        return when (role) {
            Role.INITIATOR -> DirectionalKeys(
                sessionId = sessionId,
                role = role,
                sendKey = initiatorToResponder,
                receiveKey = responderToInitiator
            )

            Role.RESPONDER -> DirectionalKeys(
                sessionId = sessionId,
                role = role,
                sendKey = responderToInitiator,
                receiveKey = initiatorToResponder
            )
        }
    }
}
