package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.AppDatabase
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class DirectionalSecureChatEngineTest {

    private lateinit var db: AppDatabase
    private lateinit var peerDb: AppDatabase
    private lateinit var manager: DirectionalSecureSessionManager
    private lateinit var engine: DirectionalSecureChatEngine
    private lateinit var peerKeys:
        DirectionalSessionKeyManager.DirectionalKeys

    private lateinit var sessionId: String

    private val peerSender = SecureMessageProcessor()

    private lateinit var peerReceiver:
        PersistentSecureMessageProcessor

    private val secret = ByteArray(32) { it.toByte() }
    private val salt = ByteArray(32) { (it + 32).toByte() }

    @Before
    fun setup() {
        val context =
            ApplicationProvider.getApplicationContext<Context>()

        db = Room.inMemoryDatabaseBuilder(
            context,
            AppDatabase::class.java
        ).build()

        peerDb = Room.inMemoryDatabaseBuilder(
            context,
            AppDatabase::class.java
        ).build()

        sessionId = "directional-engine-${UUID.randomUUID()}"

        manager = DirectionalSecureSessionManager(context)

        val localKeys = manager.createSession(
            sessionId,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.INITIATOR
        )

        localKeys.sendKey.fill(0)
        localKeys.receiveKey.fill(0)

        peerKeys = DirectionalSessionKeyManager().derive(
            sessionId,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.RESPONDER
        )

        engine = DirectionalSecureChatEngine(
            context,
            db.outgoingCounterDao(),
            db.replayStateDao()
        )

        peerReceiver = PersistentSecureMessageProcessor(
            peerDb.replayStateDao()
        )
    }

    @After
    fun cleanup() {
        try {
            if (::manager.isInitialized &&
                ::sessionId.isInitialized) {
                manager.closeSession(sessionId)
            }
        } finally {
            if (::peerKeys.isInitialized) {
                peerKeys.sendKey.fill(0)
                peerKeys.receiveKey.fill(0)
            }

            if (::db.isInitialized) db.close()
            if (::peerDb.isInitialized) peerDb.close()
        }
    }

    private fun peerPacket(
        counter: Long,
        text: String
    ): SecureMessageProcessor.Packet {
        return peerSender.encrypt(
            peerKeys.sendKey,
            sessionId,
            counter,
            text.toByteArray(Charsets.UTF_8)
        )
    }

    @Test
    fun outgoingEncryptionUsesSendKey() = runBlocking {
        val plaintext = "Alice to Bob".toByteArray()

        val packet = engine.encryptMessage(
            sessionId,
            plaintext
        )

        assertEquals(sessionId, packet.sessionId)
        assertEquals(0L, packet.counter)
        assertFalse(packet.ciphertext.contentEquals(plaintext))

        assertArrayEquals(
            plaintext,
            peerReceiver.decrypt(peerKeys.receiveKey, packet)
        )

        val second = engine.encryptMessage(
            sessionId,
            "Second message".toByteArray()
        )

        assertEquals(1L, second.counter)
    }

    @Test
    fun incomingDecryptionUsesReceiveKey() = runBlocking {
        val packet = peerPacket(0L, "Bob to Alice")

        assertArrayEquals(
            "Bob to Alice".toByteArray(),
            engine.decryptMessage(packet)
        )
    }

    @Test
    fun bidirectionalCommunicationWorks() = runBlocking {
        repeat(5) { index ->
            val aliceText = "Alice message $index".toByteArray()

            val outgoing = engine.encryptMessage(
                sessionId,
                aliceText
            )

            assertEquals(index.toLong(), outgoing.counter)

            assertArrayEquals(
                aliceText,
                peerReceiver.decrypt(
                    peerKeys.receiveKey,
                    outgoing
                )
            )

            val incoming = peerPacket(
                index.toLong(),
                "Bob reply $index"
            )

            assertArrayEquals(
                "Bob reply $index".toByteArray(),
                engine.decryptMessage(incoming)
            )
        }
    }

    @Test
    fun reflectedPacketIsRejected() = runBlocking {
        val outgoing = engine.encryptMessage(
            sessionId,
            "Reflection test".toByteArray()
        )

        assertNull(engine.decryptMessage(outgoing))

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )

        val valid = peerPacket(0L, "Valid reply")

        assertArrayEquals(
            "Valid reply".toByteArray(),
            engine.decryptMessage(valid)
        )
    }

    @Test
    fun replayedPacketIsRejected() = runBlocking {
        val packet = peerPacket(0L, "Replay test")

        assertNotNull(engine.decryptMessage(packet))
        assertNull(engine.decryptMessage(packet))

        assertEquals(
            0L,
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun tamperedCiphertextIsRejected() = runBlocking {
        val packet = peerPacket(0L, "Tampering test")

        val modified = packet.ciphertext.copyOf()

        modified[12] =
            (modified[12].toInt() xor 1).toByte()

        assertNull(
            engine.decryptMessage(
                packet.copy(ciphertext = modified)
            )
        )

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )

        assertNotNull(engine.decryptMessage(packet))
    }

    @Test
    fun tamperedCounterCannotPoisonReplayState() = runBlocking {
        val packet = peerPacket(0L, "Counter test")

        assertNull(
            engine.decryptMessage(
                packet.copy(counter = Long.MAX_VALUE)
            )
        )

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )

        assertNotNull(engine.decryptMessage(packet))

        assertNotNull(
            engine.decryptMessage(peerPacket(1L, "Next"))
        )

        assertEquals(
            1L,
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun unknownSessionIsRejected() = runBlocking {
        val unknownId = "unknown-${UUID.randomUUID()}"

        val packet = peerPacket(0L, "Unknown session")
            .copy(sessionId = unknownId)

        assertNull(engine.decryptMessage(packet))

        assertNull(
            db.replayStateDao().getLastCounter(unknownId)
        )

        try {
            engine.encryptMessage(
                unknownId,
                "Unknown".toByteArray()
            )
            fail("Unknown session must be rejected")
        } catch (_: IllegalStateException) {
        }

        assertNull(
            db.outgoingCounterDao().getNextCounter(unknownId)
        )
    }

    @Test
    fun closedSessionCannotSendOrReceive() = runBlocking {
        val incoming = peerPacket(0L, "Closed session")

        assertTrue(manager.closeSession(sessionId))
        assertNull(engine.decryptMessage(incoming))

        try {
            engine.encryptMessage(
                sessionId,
                "Must fail".toByteArray()
            )
            fail("Closed session must reject encryption")
        } catch (_: IllegalStateException) {
        }

        assertNull(
            db.outgoingCounterDao().getNextCounter(sessionId)
        )

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun malformedPacketsAreRejected() = runBlocking {
        val packet = peerPacket(0L, "Valid packet")

        assertNull(
            engine.decryptMessage(
                packet.copy(sessionId = "")
            )
        )

        assertNull(
            engine.decryptMessage(
                packet.copy(counter = -1L)
            )
        )

        assertNull(
            engine.decryptMessage(
                packet.copy(ciphertext = ByteArray(27))
            )
        )

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )

        assertNotNull(engine.decryptMessage(packet))
    }
}
