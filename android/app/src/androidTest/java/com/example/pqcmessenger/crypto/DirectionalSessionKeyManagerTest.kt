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
import javax.crypto.AEADBadTagException

@RunWith(AndroidJUnit4::class)
class DirectionalSessionKeyManagerTest {

    private val manager = DirectionalSessionKeyManager()

    private val secret = ByteArray(32) {
        it.toByte()
    }

    private val salt = ByteArray(32) {
        (it + 32).toByte()
    }

    private val sessionId = "directional-test-session"

    private fun initiator() = manager.derive(
        sessionId,
        secret,
        salt,
        DirectionalSessionKeyManager.Role.INITIATOR
    )

    private fun responder() = manager.derive(
        sessionId,
        secret,
        salt,
        DirectionalSessionKeyManager.Role.RESPONDER
    )

    @Test
    fun sendAndReceiveKeysAreDifferent() {
        val keys = initiator()

        assertEquals(32, keys.sendKey.size)
        assertEquals(32, keys.receiveKey.size)

        assertFalse(
            keys.sendKey.contentEquals(keys.receiveKey)
        )
    }

    @Test
    fun initiatorSendMatchesResponderReceive() {
        assertArrayEquals(
            initiator().sendKey,
            responder().receiveKey
        )
    }

    @Test
    fun responderSendMatchesInitiatorReceive() {
        assertArrayEquals(
            responder().sendKey,
            initiator().receiveKey
        )
    }

    @Test
    fun derivationIsDeterministic() {
        val first = initiator()
        val second = initiator()

        assertArrayEquals(first.sendKey, second.sendKey)
        assertArrayEquals(first.receiveKey, second.receiveKey)
    }

    @Test
    fun differentSessionsProduceDifferentKeys() {
        val first = initiator()

        val second = manager.derive(
            "another-session",
            secret,
            salt,
            DirectionalSessionKeyManager.Role.INITIATOR
        )

        assertFalse(
            first.sendKey.contentEquals(second.sendKey)
        )

        assertFalse(
            first.receiveKey.contentEquals(second.receiveKey)
        )
    }

    @Test
    fun differentSaltsProduceDifferentKeys() {
        val first = initiator()

        val second = manager.derive(
            sessionId,
            secret,
            ByteArray(32) { 99.toByte() },
            DirectionalSessionKeyManager.Role.INITIATOR
        )

        assertFalse(
            first.sendKey.contentEquals(second.sendKey)
        )

        assertFalse(
            first.receiveKey.contentEquals(second.receiveKey)
        )
    }

    @Test
    fun wrongDirectionKeyIsRejected() {
        val keys = initiator()
        val encryption = SessionEncryption()

        val plaintext = "Directional security".toByteArray()

        val encrypted = encryption.encrypt(
            keys.sendKey,
            plaintext
        )

        assertArrayEquals(
            plaintext,
            encryption.decrypt(
                responder().receiveKey,
                encrypted
            )
        )

        try {
            encryption.decrypt(
                keys.receiveKey,
                encrypted
            )

            fail("Wrong direction key was accepted")

        } catch (expected: AEADBadTagException) {
            // Authentication correctly failed.
        }
    }

    @Test
    fun reflectedPacketIsRejected() = runBlocking {
        val context =
            ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context,
            AppDatabase::class.java
        ).build()

        try {
            val alice = initiator()
            val bob = responder()

            val sender = SecureMessageProcessor()

            val dao = db.replayStateDao()

            val receiver =
                PersistentSecureMessageProcessor(dao)

            val plaintext =
                "Initiator to responder".toByteArray()

            val outgoing = sender.encrypt(
                alice.sendKey,
                sessionId,
                0L,
                plaintext
            )

            assertNull(
                receiver.decrypt(
                    alice.receiveKey,
                    outgoing
                )
            )

            assertNull(
                dao.getLastCounter(sessionId)
            )

            val reply =
                "Responder to initiator".toByteArray()

            val incoming = sender.encrypt(
                bob.sendKey,
                sessionId,
                0L,
                reply
            )

            assertArrayEquals(
                reply,
                receiver.decrypt(
                    alice.receiveKey,
                    incoming
                )
            )

            assertEquals(
                0L,
                dao.getLastCounter(sessionId)
            )

            assertNull(
                receiver.decrypt(
                    alice.receiveKey,
                    incoming
                )
            )
        } finally {
            db.close()
        }
    }
}
