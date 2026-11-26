package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.AppDatabase
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Before
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class DirectionalEngineConcurrencyTest {

    private lateinit var context: Context
    private lateinit var manager: DirectionalSecureSessionManager
    private lateinit var engine: DirectionalSecureChatEngine
    private lateinit var databaseName: String
    private lateinit var sessionId: String

    private var database: AppDatabase? = null

    private val sessions = mutableListOf<String>()

    private val secret = ByteArray(32) { it.toByte() }
    private val salt = ByteArray(32) { (it + 32).toByte() }

    @Before
    fun setup() {
        context = ApplicationProvider.getApplicationContext()

        databaseName = "concurrency-${UUID.randomUUID()}.db"
        sessionId = "concurrent-${UUID.randomUUID()}"

        reopen()

        createSession(sessionId)
    }

    private fun reopen() {
        database?.close()
        database = null

        val db = Room.databaseBuilder(
            context,
            AppDatabase::class.java,
            databaseName
        ).build()

        database = db

        manager = DirectionalSecureSessionManager(context)

        engine = DirectionalSecureChatEngine(
            context,
            db.outgoingCounterDao(),
            db.replayStateDao()
        )
    }

    private fun createSession(id: String) {
        sessions.add(id)

        val keys = manager.createSession(
            id,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.INITIATOR
        )

        keys.sendKey.fill(0)
        keys.receiveKey.fill(0)
    }

    private fun peerKeys(
        id: String
    ): DirectionalSessionKeyManager.DirectionalKeys {
        return DirectionalSessionKeyManager().derive(
            id,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.RESPONDER
        )
    }

    private fun peerPacket(
        id: String,
        counter: Long,
        text: String
    ): SecureMessageProcessor.Packet {

        val keys = peerKeys(id)

        try {
            return SecureMessageProcessor().encrypt(
                keys.sendKey,
                id,
                counter,
                text.toByteArray(Charsets.UTF_8)
            )
        } finally {
            keys.sendKey.fill(0)
            keys.receiveKey.fill(0)
        }
    }

    private suspend fun sendBatch(
        id: String,
        count: Int
    ): List<Pair<ByteArray, SecureMessageProcessor.Packet>> =
        coroutineScope {
            (0 until count).map { index ->
                async(Dispatchers.IO) {
                    val plaintext =
                        "Message $index".toByteArray(Charsets.UTF_8)

                    plaintext to engine.encryptMessage(
                        id,
                        plaintext
                    )
                }
            }.awaitAll()
        }

    @After
    fun cleanup() {
        try {
            if (::manager.isInitialized) {
                sessions.forEach {
                    manager.closeSession(it)
                }
            }
        } finally {
            database?.close()

            if (::context.isInitialized &&
                ::databaseName.isInitialized) {
                context.deleteDatabase(databaseName)
            }
        }
    }

    @Test
    fun concurrentMessagesReceiveUniqueCounters() = runBlocking {

        val results = sendBatch(sessionId, 100)

        val counters = results.map {
            it.second.counter
        }

        assertEquals(100, counters.size)
        assertEquals(100, counters.toSet().size)

        assertEquals(
            (0L..99L).toList(),
            counters.sorted()
        )

        assertEquals(
            100L,
            database!!.outgoingCounterDao()
                .getNextCounter(sessionId)
        )
    }

    @Test
    fun concurrentEncryptionPreservesAllMessages() = runBlocking {

        val results = sendBatch(sessionId, 100)

        val keys = peerKeys(sessionId)

        val peerDb = Room.inMemoryDatabaseBuilder(
            context,
            AppDatabase::class.java
        ).build()

        try {
            val receiver = PersistentSecureMessageProcessor(
                peerDb.replayStateDao()
            )

            val ordered = results.sortedBy {
                it.second.counter
            }

            for ((plaintext, packet) in ordered) {
                assertEquals(sessionId, packet.sessionId)

                assertArrayEquals(
                    plaintext,
                    receiver.decrypt(
                        keys.receiveKey,
                        packet
                    )
                )
            }

            assertEquals(
                99L,
                peerDb.replayStateDao()
                    .getLastCounter(sessionId)
            )
        } finally {
            keys.sendKey.fill(0)
            keys.receiveKey.fill(0)
            peerDb.close()
        }
    }

    @Test
    fun concurrentReplayAcceptsOnlyOnePacket() = runBlocking {

        val packet = peerPacket(
            sessionId,
            0L,
            "Concurrent replay"
        )

        val results = (1..50).map {
            async(Dispatchers.IO) {
                engine.decryptMessage(packet)
            }
        }.awaitAll()

        val accepted = results.filterNotNull()

        assertEquals(1, accepted.size)

        assertArrayEquals(
            "Concurrent replay".toByteArray(),
            accepted.single()
        )

        assertEquals(
            0L,
            database!!.replayStateDao()
                .getLastCounter(sessionId)
        )

        assertNull(engine.decryptMessage(packet))
    }

    @Test
    fun concurrentForgedPacketsCannotPoisonState() = runBlocking {

        val valid = peerPacket(
            sessionId,
            0L,
            "Authentic message"
        )

        val forged = (1..50).map { index ->
            valid.copy(
                counter = Long.MAX_VALUE - index.toLong()
            )
        }

        val packets = (forged + valid).shuffled()

        val results = packets.map { packet ->
            async(Dispatchers.IO) {
                packet to engine.decryptMessage(packet)
            }
        }.awaitAll()

        val accepted = results.filter {
            it.second != null
        }

        assertEquals(1, accepted.size)
        assertEquals(0L, accepted.single().first.counter)

        assertArrayEquals(
            "Authentic message".toByteArray(),
            accepted.single().second
        )

        assertEquals(
            0L,
            database!!.replayStateDao()
                .getLastCounter(sessionId)
        )

        assertArrayEquals(
            "Fresh".toByteArray(),
            engine.decryptMessage(
                peerPacket(sessionId, 1L, "Fresh")
            )
        )
    }

    @Test
    fun concurrentSessionsRemainIndependent() = runBlocking {

        val secondId = "concurrent-${UUID.randomUUID()}"

        createSession(secondId)

        val firstJob = async(Dispatchers.IO) {
            sendBatch(sessionId, 50)
        }

        val secondJob = async(Dispatchers.IO) {
            sendBatch(secondId, 50)
        }

        val first = firstJob.await()
        val second = secondJob.await()

        assertEquals(
            (0L..49L).toList(),
            first.map { it.second.counter }.sorted()
        )

        assertEquals(
            (0L..49L).toList(),
            second.map { it.second.counter }.sorted()
        )

        assertTrue(
            first.all {
                it.second.sessionId == sessionId
            }
        )

        assertTrue(
            second.all {
                it.second.sessionId == secondId
            }
        )

        val firstIncoming = peerPacket(
            sessionId,
            5L,
            "Session A"
        )

        val secondIncoming = peerPacket(
            secondId,
            1L,
            "Session B"
        )

        val receiveA = async(Dispatchers.IO) {
            engine.decryptMessage(firstIncoming)
        }

        val receiveB = async(Dispatchers.IO) {
            engine.decryptMessage(secondIncoming)
        }

        assertArrayEquals(
            "Session A".toByteArray(),
            receiveA.await()
        )

        assertArrayEquals(
            "Session B".toByteArray(),
            receiveB.await()
        )

        assertEquals(
            5L,
            database!!.replayStateDao()
                .getLastCounter(sessionId)
        )

        assertEquals(
            1L,
            database!!.replayStateDao()
                .getLastCounter(secondId)
        )

        assertEquals(
            50L,
            database!!.outgoingCounterDao()
                .getNextCounter(sessionId)
        )

        assertEquals(
            50L,
            database!!.outgoingCounterDao()
                .getNextCounter(secondId)
        )
    }

    @Test
    fun concurrentCountersSurviveDatabaseReopen() = runBlocking {

        val results = sendBatch(sessionId, 100)

        assertEquals(
            (0L..99L).toList(),
            results.map { it.second.counter }.sorted()
        )

        reopen()

        val next = engine.encryptMessage(
            sessionId,
            "After concurrent batch".toByteArray()
        )

        assertEquals(100L, next.counter)

        assertEquals(
            101L,
            database!!.outgoingCounterDao()
                .getNextCounter(sessionId)
        )
    }
}
