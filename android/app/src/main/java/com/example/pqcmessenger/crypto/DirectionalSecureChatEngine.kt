package com.example.pqcmessenger.crypto

import android.content.Context
import com.example.pqcmessenger.data.OutgoingCounterDao
import com.example.pqcmessenger.data.ReplayStateDao
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class DirectionalSecureChatEngine(
    context: Context,
    private val counterDao: OutgoingCounterDao,
    replayDao: ReplayStateDao
) {

    private val sessionManager =
        DirectionalSecureSessionManager(context)

    private val sender = SecureMessageProcessor()

    private val receiver =
        PersistentSecureMessageProcessor(replayDao)

    suspend fun encryptMessage(
        sessionId: String,
        plaintext: ByteArray
    ): SecureMessageProcessor.Packet =
        withContext(Dispatchers.IO) {

            require(sessionId.isNotBlank())

            val keys = sessionManager.loadSession(sessionId)
                ?: error("Directional session not found")

            try {
                val counter =
                    counterDao.allocateCounter(sessionId)

                sender.encrypt(
                    key = keys.sendKey,
                    sessionId = sessionId,
                    counter = counter,
                    plaintext = plaintext
                )
            } finally {
                keys.sendKey.fill(0)
                keys.receiveKey.fill(0)
            }
        }

    suspend fun decryptMessage(
        packet: SecureMessageProcessor.Packet
    ): ByteArray? =
        withContext(Dispatchers.IO) {

            if (
                packet.sessionId.isBlank() ||
                packet.counter < 0 ||
                packet.ciphertext.size < 28
            ) {
                return@withContext null
            }

            val keys =
                sessionManager.loadSession(packet.sessionId)
                    ?: return@withContext null

            try {
                receiver.decrypt(
                    key = keys.receiveKey,
                    packet = packet
                )
            } finally {
                keys.sendKey.fill(0)
                keys.receiveKey.fill(0)
            }
        }
}
