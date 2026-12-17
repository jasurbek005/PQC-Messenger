package com.example.pqcmessenger.crypto

/** Both devices derive opposite roles regardless of connection order. */
internal object LanChat {
    const val MAX_TEXT_BYTES = 4096

    fun role(pin: IdentityVault.Pin): PqcmV1.Role {
        require(pin.local != pin.peer)
        return if (pin.local < pin.peer) PqcmV1.Role.INITIATOR else PqcmV1.Role.RESPONDER
    }

    fun send(link: LanLink, text: String): Boolean {
        if (text.length > MAX_TEXT_BYTES || text.isBlank()) return false
        val bytes = try {
            text.encodeToByteArray(throwOnInvalidSequence = true)
        } catch (_: java.nio.charset.CharacterCodingException) {
            return false
        }
        return try {
            bytes.size <= MAX_TEXT_BYTES && link.trySend(bytes)
        } finally {
            bytes.fill(0)
        }
    }

    fun receive(bytes: ByteArray): String = try {
        require(bytes.size in 1..MAX_TEXT_BYTES)
        bytes.decodeToString(throwOnInvalidSequence = true).also { require(it.isNotBlank()) }
    } finally {
        bytes.fill(0)
    }
}
