package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.AppDatabase
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class SecureChatEngineTest {

    @Test
    fun encryptDecryptAndRejectReplay() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val db = Room.inMemoryDatabaseBuilder(
            context,
            AppDatabase::class.java
        ).build()

        val manager = SecureSessionManager(context)
        val sessionId = "engine-test-${UUID.randomUUID()}"

        try {
            val sharedSecret = ByteArray(32) { it.toByte() }
            val salt = ByteArray(32) { (it + 32).toByte() }

            manager.createSession(sessionId, sharedSecret, salt)

            val engine = SecureChatEngine(
                context,
                db.outgoingCounterDao()
            )

            val plaintext = "PQC Messenger secure message"
                .toByteArray(Charsets.UTF_8)

            val packet = engine.encryptMessage(
                sessionId,
                plaintext
            )

            assertEquals(sessionId, packet.sessionId)
            assertEquals(0L, packet.counter)
            assertFalse(packet.ciphertext.contentEquals(plaintext))

            val receiver = PersistentSecureMessageProcessor(
                db.replayStateDao()
            )

            val key = manager.loadSession(sessionId)
            assertNotNull(key)

            val decrypted = receiver.decrypt(key!!, packet)
            assertArrayEquals(plaintext, decrypted)

            val replayed = receiver.decrypt(key, packet)
            assertNull(replayed)

            val secondPacket = engine.encryptMessage(
                sessionId,
                "Second message".toByteArray()
            )

            assertEquals(1L, secondPacket.counter)
        } finally {
            manager.closeSession(sessionId)
            db.close()
        }
    }
}
