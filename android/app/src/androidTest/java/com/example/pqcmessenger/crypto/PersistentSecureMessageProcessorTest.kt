package com.example.pqcmessenger.crypto

import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pqcmessenger.data.AppDatabase
import com.example.pqcmessenger.data.migration.MIGRATION_1_2
import com.example.pqcmessenger.data.migration.MIGRATION_2_3
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PersistentSecureMessageProcessorTest {

    private val context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext

    private val dbName = "persistent_crypto_test.db"

    private fun openDb(): AppDatabase =
        Room.databaseBuilder(
            context,
            AppDatabase::class.java,
            dbName
        ).addMigrations(
            MIGRATION_1_2,
            MIGRATION_2_3
        ).build()

    @Test
    fun authenticatedMessagesRejectReplayAfterReopen() = runBlocking {
        context.deleteDatabase(dbName)

        val key = ByteArray(32) { it.toByte() }
        val sender = SecureMessageProcessor()
        val message = "PQC secure message".toByteArray()

        val first = sender.encrypt(
            key, "session-test", 1, message
        )

        val db1 = openDb()

        try {
            val receiver = PersistentSecureMessageProcessor(
                db1.replayStateDao()
            )

            assertArrayEquals(
                message,
                receiver.decrypt(key, first)
            )

            assertNull(receiver.decrypt(key, first))
        } finally {
            db1.close()
        }

        val db2 = openDb()

        try {
            val receiver = PersistentSecureMessageProcessor(
                db2.replayStateDao()
            )

            assertNull(receiver.decrypt(key, first))

            val second = sender.encrypt(
                key, "session-test", 2, message
            )

            assertArrayEquals(
                message,
                receiver.decrypt(key, second)
            )
        } finally {
            db2.close()
            context.deleteDatabase(dbName)
        }
    }

    @Test
    fun invalidAuthenticationDoesNotAdvanceCounter() = runBlocking {
        context.deleteDatabase(dbName)

        val key = ByteArray(32) { (it + 1).toByte() }
        val sender = SecureMessageProcessor()
        val db = openDb()

        try {
            val receiver = PersistentSecureMessageProcessor(
                db.replayStateDao()
            )

            val valid = sender.encrypt(
                key,
                "session-auth",
                5,
                "hello".toByteArray()
            )

            val tampered = valid.copy(
                ciphertext = valid.ciphertext.copyOf()
            )

            tampered.ciphertext[
                tampered.ciphertext.lastIndex
            ] = (tampered.ciphertext.last().toInt() xor 1).toByte()

            assertNull(
                "Tampered ciphertext must fail authentication",
                receiver.decrypt(key, tampered)
            )

            assertNull(
                db.replayStateDao()
                    .getLastCounter("session-auth")
            )

            assertArrayEquals(
                "hello".toByteArray(),
                receiver.decrypt(key, valid)
            )

            assertEquals(
                5L,
                db.replayStateDao()
                    .getLastCounter("session-auth")
            )

            assertNull(receiver.decrypt(key, valid))
        } finally {
            db.close()
            context.deleteDatabase(dbName)
        }
    }

    @Test
    fun concurrentDuplicateIsAcceptedOnce() = runBlocking {
        context.deleteDatabase(dbName)

        val db = openDb()

        try {
            val key = ByteArray(32) { (it + 2).toByte() }
            val sender = SecureMessageProcessor()
            val receiver = PersistentSecureMessageProcessor(
                db.replayStateDao()
            )

            val packet = sender.encrypt(
                key,
                "session-concurrent",
                15,
                "parallel test".toByteArray()
            )

            val results = kotlinx.coroutines.coroutineScope {
                (1..20).map {
                    async(
                        kotlinx.coroutines.Dispatchers.IO
                    ) {
                        receiver.decrypt(key, packet)
                    }
                }.map { it.await() }
            }

            assertEquals(
                1,
                results.count { it != null }
            )

            assertEquals(
                15L,
                db.replayStateDao()
                    .getLastCounter("session-concurrent")
            )
        } finally {
            db.close()
            context.deleteDatabase(dbName)
        }
    }

}
