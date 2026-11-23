package com.example.pqcmessenger.crypto

import android.content.Context

class SecureSessionManager(context: Context) {

    companion object {
        private val sessionLock = Any()
    }

    private val keyManager = SessionKeyManager()
    private val storage = SessionKeyStorage(context)

    fun createSession(
        sessionId: String,
        sharedSecret: ByteArray,
        salt: ByteArray
    ): SessionKeyManager.SessionKey {
        val session = keyManager.derive(
            sessionId,
            sharedSecret,
            salt
        )

        synchronized(sessionLock) {
            check(storage.load(session.sessionId) == null) {
                "Session ID already exists"
            }

            storage.save(session.sessionId, session.key)
        }

        return session
    }

    fun loadSession(sessionId: String): ByteArray? {
        return synchronized(sessionLock) {
            storage.load(sessionId)
        }
    }

    fun closeSession(sessionId: String): Boolean {
        return synchronized(sessionLock) {
            storage.delete(sessionId)
        }
    }
}
