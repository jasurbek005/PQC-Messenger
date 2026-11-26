package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.AppDatabase
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Before
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class DirectionalEnginePersistenceTest {

    private lateinit var context: Context
    private lateinit var databaseName: String
    private lateinit var manager: DirectionalSecureSessionManager
    private lateinit var engine: DirectionalSecureChatEngine
    private lateinit var sessionId: String

    private var database: AppDatabase? = null

    private val sessions = mutableListOf<String>()

    private val secret = ByteArray(32) { it.toByte() }
    private val salt = ByteArray(32) { (it + 32).toByte() }

    @Before
    fun setup() {
        context = ApplicationProvider.getApplicationContext()

        databaseName = "engine-persistence-${UUID.randomUUID()}.db"

        sessionId = "persistent-${UUID.randomUUID()}"

        reopen()

        createSession(sessionId)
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

    private fun peerPacket(
        id: String,
        counter: Long,
        text: String
    ): SecureMessageProcessor.Packet {

        val keys = DirectionalSessionKeyManager().derive(
            id,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.RESPONDER
        )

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
    fun directionalKeysSurviveReopen() = runBlocking {

        val before = manager.loadSession(sessionId)!!

        try {
            reopen()

            val after = manager.loadSession(sessionId)!!

            try {
                assertEquals(before.sessionId, after.sessionId)
                assertEquals(before.role, after.role)

                assertArrayEquals(
                    before.sendKey,
                    after.sendKey
                )

                assertArrayEquals(
                    before.receiveKey,
                    after.receiveKey
                )
            } finally {
                after.sendKey.fill(0)
                after.receiveKey.fill(0)
            }
        } finally {
            before.sendKey.fill(0)
            before.receiveKey.fill(0)
        }
    }

    @Test
    fun outgoingCounterSurvivesReopen() = runBlocking {

        val first = engine.encryptMessage(
            sessionId,
            "First".toByteArray()
        )

        assertEquals(0L, first.counter)

        reopen()

        val second = engine.encryptMessage(
            sessionId,
            "Second".toByteArray()
        )

        assertEquals(1L, second.counter)

        reopen()

        val third = engine.encryptMessage(
            sessionId,
            "Third".toByteArray()
        )

        assertEquals(2L, third.counter)

        assertEquals(
            3L,
            database!!.outgoingCounterDao()
                .getNextCounter(sessionId)
        )
    }

    @Test
    fun replayProtectionSurvivesReopen() = runBlocking {

        val first = peerPacket(
            sessionId,
            0L,
            "Original"
        )

        assertNotNull(engine.decryptMessage(first))

        val second = peerPacket(
            sessionId,
            1L,
            "Second"
        )

        assertNotNull(engine.decryptMessage(second))

        reopen()

        assertNull(engine.decryptMessage(first))
        assertNull(engine.decryptMessage(second))

        assertEquals(
            1L,
            database!!.replayStateDao()
                .getLastCounter(sessionId)
        )

        val third = peerPacket(
            sessionId,
            2L,
            "Fresh"
        )

        assertArrayEquals(
            "Fresh".toByteArray(),
            engine.decryptMessage(third)
        )
    }

    @Test
    fun communicationWorksAfterReopen() = runBlocking {

        val before = peerPacket(
            sessionId,
            0L,
            "Before reopen"
        )

        assertNotNull(engine.decryptMessage(before))

        engine.encryptMessage(
            sessionId,
            "Initial outgoing".toByteArray()
        )

        reopen()

        val plaintext = "After reopen".toByteArray()

        val outgoing = engine.encryptMessage(
            sessionId,
            plaintext
        )

        assertEquals(1L, outgoing.counter)

        val peerKeys = DirectionalSessionKeyManager().derive(
            sessionId,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.RESPONDER
        )

        try {
            assertArrayEquals(
                plaintext,
                SecureMessageProcessor().decrypt(
                    peerKeys.receiveKey,
                    outgoing
                )
            )
        } finally {
            peerKeys.sendKey.fill(0)
            peerKeys.receiveKey.fill(0)
        }

        val incoming = peerPacket(
            sessionId,
            1L,
            "Reply after reopen"
        )

        assertArrayEquals(
            "Reply after reopen".toByteArray(),
            engine.decryptMessage(incoming)
        )

        assertNull(engine.decryptMessage(before))
    }

    @Test
    fun closedSessionRemainsClosedAfterReopen() = runBlocking {

        val incoming = peerPacket(
            sessionId,
            0L,
            "Closed session"
        )

        assertTrue(manager.closeSession(sessionId))

        reopen()

        assertNull(manager.loadSession(sessionId))
        assertNull(engine.decryptMessage(incoming))

        try {
            engine.encryptMessage(
                sessionId,
                "Must fail".toByteArray()
            )

            fail("Closed session must not encrypt")
        } catch (_: IllegalStateException) {
        }

        assertNull(
            database!!.outgoingCounterDao()
                .getNextCounter(sessionId)
        )
    }

    @Test
    fun sessionStatesRemainIndependentAfterReopen() = runBlocking {

        val secondId = "persistent-${UUID.randomUUID()}"

        createSession(secondId)

        repeat(3) {
            engine.encryptMessage(
                sessionId,
                "Session A".toByteArray()
            )
        }

        engine.encryptMessage(
            secondId,
            "Session B".toByteArray()
        )

        assertNotNull(
            engine.decryptMessage(
                peerPacket(sessionId, 5L, "A")
            )
        )

        assertNotNull(
            engine.decryptMessage(
                peerPacket(secondId, 1L, "B")
            )
        )

        reopen()

        assertEquals(
            3L,
            engine.encryptMessage(
                sessionId,
                "Next A".toByteArray()
            ).counter
        )

        assertEquals(
            1L,
            engine.encryptMessage(
                secondId,
                "Next B".toByteArray()
            ).counter
        )

        assertNull(
            engine.decryptMessage(
                peerPacket(sessionId, 4L, "Old A")
            )
        )

        assertNull(
            engine.decryptMessage(
                peerPacket(secondId, 1L, "Old B")
            )
        )

        assertNotNull(
            engine.decryptMessage(
                peerPacket(sessionId, 6L, "New A")
            )
        )

        assertNotNull(
            engine.decryptMessage(
                peerPacket(secondId, 2L, "New B")
            )
        )

        assertEquals(
            6L,
            database!!.replayStateDao()
                .getLastCounter(sessionId)
        )

        assertEquals(
            2L,
            database!!.replayStateDao()
                .getLastCounter(secondId)
        )
    }
}
