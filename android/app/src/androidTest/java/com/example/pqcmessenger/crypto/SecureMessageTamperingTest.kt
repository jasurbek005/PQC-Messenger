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

@RunWith(AndroidJUnit4::class)
class SecureMessageTamperingTest {

    private val key = ByteArray(32) { it.toByte() }

    private val plaintext =
        "PQC Messenger security test".toByteArray()

    private val sender = SecureMessageProcessor()

    private suspend fun verifyRejected(
        receiver: PersistentSecureMessageProcessor,
        testKey: ByteArray,
        packet: SecureMessageProcessor.Packet
    ) {
        assertNull(
            "Modified packet was not rejected",
            receiver.decrypt(testKey, packet)
        )
    }

    @Test
    fun modifiedCiphertextIsRejected() = runBlocking {
        val context =
            ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context, AppDatabase::class.java
        ).build()

        try {
            val receiver = PersistentSecureMessageProcessor(
                db.replayStateDao()
            )

            val packet = sender.encrypt(
                key, "session-A", 0L, plaintext
            )

            val modified = packet.ciphertext.copyOf()
            val last = modified.lastIndex

            modified[last] =
                (modified[last].toInt() xor 1).toByte()

            verifyRejected(
                receiver,
                key,
                packet.copy(ciphertext = modified)
            )

            assertNull(
                db.replayStateDao().getLastCounter("session-A")
            )
        } finally {
            db.close()
        }
    }

    @Test
    fun modifiedCounterIsRejected() = runBlocking {
        val context =
            ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context, AppDatabase::class.java
        ).build()

        try {
            val receiver = PersistentSecureMessageProcessor(
                db.replayStateDao()
            )

            val packet = sender.encrypt(
                key, "session-B", 0L, plaintext
            )

            verifyRejected(
                receiver,
                key,
                packet.copy(counter = Long.MAX_VALUE)
            )

            assertNull(
                db.replayStateDao().getLastCounter("session-B")
            )
        } finally {
            db.close()
        }
    }

    @Test
    fun modifiedSessionIdIsRejected() = runBlocking {
        val context =
            ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context, AppDatabase::class.java
        ).build()

        try {
            val receiver = PersistentSecureMessageProcessor(
                db.replayStateDao()
            )

            val packet = sender.encrypt(
                key, "session-C", 0L, plaintext
            )

            verifyRejected(
                receiver,
                key,
                packet.copy(sessionId = "fake-session")
            )

            assertNull(
                db.replayStateDao().getLastCounter("fake-session")
            )

            assertNull(
                db.replayStateDao().getLastCounter("session-C")
            )
        } finally {
            db.close()
        }
    }

    @Test
    fun wrongKeyIsRejected() = runBlocking {
        val context =
            ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context, AppDatabase::class.java
        ).build()

        try {
            val receiver = PersistentSecureMessageProcessor(
                db.replayStateDao()
            )

            val packet = sender.encrypt(
                key, "session-D", 0L, plaintext
            )

            val wrongKey = ByteArray(32) { 99.toByte() }

            verifyRejected(receiver, wrongKey, packet)

            assertNull(
                db.replayStateDao().getLastCounter("session-D")
            )
        } finally {
            db.close()
        }
    }

    @Test
    fun forgedPacketDoesNotPoisonReplayState() = runBlocking {
        val context =
            ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context, AppDatabase::class.java
        ).build()

        try {
            val dao = db.replayStateDao()
            val receiver = PersistentSecureMessageProcessor(dao)

            val first = sender.encrypt(
                key, "session-E", 0L, plaintext
            )

            assertArrayEquals(
                plaintext,
                receiver.decrypt(key, first)
            )

            assertEquals(0L, dao.getLastCounter("session-E"))

            val second = sender.encrypt(
                key, "session-E", 1L, plaintext
            )

            val forged = second.copy(
                counter = Long.MAX_VALUE
            )

            verifyRejected(receiver, key, forged)

            assertEquals(0L, dao.getLastCounter("session-E"))

            assertArrayEquals(
                plaintext,
                receiver.decrypt(key, second)
            )

            assertEquals(1L, dao.getLastCounter("session-E"))

            assertNull(receiver.decrypt(key, second))
        } finally {
            db.close()
        }
    }
}
