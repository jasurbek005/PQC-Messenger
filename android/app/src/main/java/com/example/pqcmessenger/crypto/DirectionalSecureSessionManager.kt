package com.example.pqcmessenger.crypto

import android.content.Context

class DirectionalSecureSessionManager(context: Context) {

    private val keyManager = DirectionalSessionKeyManager()
    private val storage = DirectionalSessionKeyStorage(context)

    fun createSession(
        sessionId: String,
        sharedSecret: ByteArray,
        salt: ByteArray,
        role: DirectionalSessionKeyManager.Role
    ): DirectionalSessionKeyManager.DirectionalKeys {

        val keys = keyManager.derive(
            sessionId = sessionId,
            sharedSecret = sharedSecret,
            salt = salt,
            role = role
        )

        try {
            storage.save(keys)
            return keys
        } catch (e: Exception) {
            keys.sendKey.fill(0)
            keys.receiveKey.fill(0)
            throw e
        }
    }

    fun loadSession(
        sessionId: String
    ): DirectionalSessionKeyManager.DirectionalKeys? {
        require(sessionId.isNotBlank())
        return storage.load(sessionId)
    }

    fun closeSession(sessionId: String): Boolean {
        require(sessionId.isNotBlank())
        return storage.delete(sessionId)
    }
}
