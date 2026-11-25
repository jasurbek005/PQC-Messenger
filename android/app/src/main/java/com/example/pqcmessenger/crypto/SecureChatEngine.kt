package com.example.pqcmessenger.crypto

import android.content.Context
import com.example.pqcmessenger.data.OutgoingCounterDao

class SecureChatEngine(
    context: Context,
    private val counterDao: OutgoingCounterDao,
    private val processor: SecureMessageProcessor = SecureMessageProcessor()
) {

    private val sessionManager = SecureSessionManager(context)

    suspend fun encryptMessage(
        sessionId: String,
        plaintext: ByteArray
    ): SecureMessageProcessor.Packet {

        require(sessionId.isNotBlank()) {
            "Session ID must not be blank"
        }

        val key = sessionManager.loadSession(sessionId)
            ?: error("Session key not found")

        val counter = counterDao.allocateCounter(sessionId)

        return processor.encrypt(
            key = key,
            sessionId = sessionId,
            counter = counter,
            plaintext = plaintext
        )
    }
}
