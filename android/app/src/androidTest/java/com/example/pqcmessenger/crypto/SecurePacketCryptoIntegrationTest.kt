package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.AppDatabase
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Before
import org.junit.Test
import org.junit.Assert.*
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SecurePacketCryptoIntegrationTest {

    private lateinit var db: AppDatabase
    private lateinit var peerDb: AppDatabase

    private lateinit var receiver:
        PersistentSecureMessageProcessor

    private lateinit var peerReceiver:
        PersistentSecureMessageProcessor

    private val sender = SecureMessageProcessor()

    private val key = ByteArray(32) {
        (it + 1).toByte()
    }

    private val sessionId = "crypto-integration-session"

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

        receiver = PersistentSecureMessageProcessor(
            db.replayStateDao()
        )

        peerReceiver = PersistentSecureMessageProcessor(
            peerDb.replayStateDao()
        )
    }

    @After
    fun cleanup() {
        key.fill(0)
        db.close()
        peerDb.close()
    }

    private fun transport(
        packet: SecureMessageProcessor.Packet
    ): SecureMessageProcessor.Packet {
        return requireNotNull(
            SecurePacketCodec.decode(
                SecurePacketCodec.encode(packet)
            )
        )
    }

    private fun encrypt(
        counter: Long = 0L,
        plaintext: ByteArray = "Secure message".toByteArray()
    ): SecureMessageProcessor.Packet {
        return sender.encrypt(
            key,
            sessionId,
            counter,
            plaintext
        )
    }

    @Test
    fun encryptedPacketRoundTrip() = runBlocking {
        val plaintext = "PQC Messenger".toByteArray()

        val packet = transport(
            encrypt(plaintext = plaintext)
        )

        assertArrayEquals(
            plaintext,
            receiver.decrypt(key, packet)
        )
    }

    @Test
    fun unicodeMessageRoundTrip() = runBlocking {
        val plaintext =
            "O‘zbekiston — xavfsiz aloqa 🔐".toByteArray()

        assertArrayEquals(
            plaintext,
            receiver.decrypt(
                key,
                transport(encrypt(plaintext = plaintext))
            )
        )
    }

    @Test
    fun emptyMessageRoundTrip() = runBlocking {
        val plaintext = ByteArray(0)

        val packet = transport(
            encrypt(plaintext = plaintext)
        )

        assertEquals(28, packet.ciphertext.size)

        assertArrayEquals(
            plaintext,
            receiver.decrypt(key, packet)
        )
    }

    @Test
    fun binaryMessageRoundTrip() = runBlocking {
        val plaintext = ByteArray(4096) {
            (it % 256).toByte()
        }

        assertArrayEquals(
            plaintext,
            receiver.decrypt(
                key,
                transport(encrypt(plaintext = plaintext))
            )
        )
    }

    @Test
    fun modifiedCiphertextRejected() = runBlocking {
        val original = encrypt()

        val modified = original.ciphertext.copyOf()
        modified[12] = (modified[12].toInt() xor 1).toByte()

        val forged = transport(
            original.copy(ciphertext = modified)
        )

        assertNull(receiver.decrypt(key, forged))

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun modifiedAuthenticationTagRejected() = runBlocking {
        val original = encrypt()

        val modified = original.ciphertext.copyOf()
        val last = modified.lastIndex

        modified[last] = (modified[last].toInt() xor 1).toByte()

        val forged = transport(
            original.copy(ciphertext = modified)
        )

        assertNull(receiver.decrypt(key, forged))

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun modifiedSessionIdRejected() = runBlocking {
        val forgedId = "forged-session"

        val forged = transport(
            encrypt().copy(sessionId = forgedId)
        )

        assertNull(receiver.decrypt(key, forged))

        assertNull(
            db.replayStateDao().getLastCounter(forgedId)
        )
    }

    @Test
    fun modifiedCounterRejected() = runBlocking {
        val forged = transport(
            encrypt().copy(counter = Long.MAX_VALUE)
        )

        assertNull(receiver.decrypt(key, forged))

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun wrongKeyRejected() = runBlocking {
        val wrongKey = ByteArray(32) { 99.toByte() }

        try {
            assertNull(
                receiver.decrypt(
                    wrongKey,
                    transport(encrypt())
                )
            )

            assertNull(
                db.replayStateDao().getLastCounter(sessionId)
            )
        } finally {
            wrongKey.fill(0)
        }
    }

    @Test
    fun serializedReplayRejected() = runBlocking {
        val plaintext = "Replay test".toByteArray()

        val encoded = SecurePacketCodec.encode(
            encrypt(plaintext = plaintext)
        )

        val first = requireNotNull(
            SecurePacketCodec.decode(encoded)
        )

        val second = requireNotNull(
            SecurePacketCodec.decode(encoded.copyOf())
        )

        assertArrayEquals(
            plaintext,
            receiver.decrypt(key, first)
        )

        assertNull(receiver.decrypt(key, second))

        assertEquals(
            0L,
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun forgedPacketCannotPoisonReplayState() = runBlocking {
        val plaintext = "Authentic message".toByteArray()

        val original = encrypt(
            counter = 5L,
            plaintext = plaintext
        )

        val forged = transport(
            original.copy(counter = Long.MAX_VALUE)
        )

        assertNull(receiver.decrypt(key, forged))

        assertNull(
            db.replayStateDao().getLastCounter(sessionId)
        )

        assertArrayEquals(
            plaintext,
            receiver.decrypt(key, transport(original))
        )

        assertEquals(
            5L,
            db.replayStateDao().getLastCounter(sessionId)
        )
    }

    @Test
    fun bidirectionalSerializedCommunication() = runBlocking {
        val manager = DirectionalSessionKeyManager()

        val secret = ByteArray(32) { 11.toByte() }
        val salt = ByteArray(32) { 22.toByte() }

        val alice = manager.derive(
            sessionId,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.INITIATOR
        )

        val bob = manager.derive(
            sessionId,
            secret,
            salt,
            DirectionalSessionKeyManager.Role.RESPONDER
        )

        try {
            repeat(10) { index ->
                val outgoing =
                    "Alice to Bob $index".toByteArray()

                val incoming =
                    "Bob to Alice $index".toByteArray()

                val alicePacket = transport(
                    sender.encrypt(
                        alice.sendKey,
                        sessionId,
                        index.toLong(),
                        outgoing
                    )
                )

                val bobPacket = transport(
                    sender.encrypt(
                        bob.sendKey,
                        sessionId,
                        index.toLong(),
                        incoming
                    )
                )

                assertArrayEquals(
                    outgoing,
                    peerReceiver.decrypt(
                        bob.receiveKey,
                        alicePacket
                    )
                )

                assertArrayEquals(
                    incoming,
                    receiver.decrypt(
                        alice.receiveKey,
                        bobPacket
                    )
                )
            }

            assertEquals(
                9L,
                db.replayStateDao().getLastCounter(sessionId)
            )

            assertEquals(
                9L,
                peerDb.replayStateDao().getLastCounter(sessionId)
            )
        } finally {
            secret.fill(0)
            salt.fill(0)
            alice.sendKey.fill(0)
            alice.receiveKey.fill(0)
            bob.sendKey.fill(0)
            bob.receiveKey.fill(0)
        }
    }
}
