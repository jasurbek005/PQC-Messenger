package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.security.SecureRandom
import javax.crypto.AEADBadTagException

@RunWith(AndroidJUnit4::class)
class SecureMessageProcessorTest {

    private fun randomKey(): ByteArray {
        return ByteArray(32).also {
            SecureRandom().nextBytes(it)
        }
    }

    @Test
    fun validMessageIsAccepted() {
        val processor = SecureMessageProcessor()
        val key = randomKey()
        val message = "Salom PQC Messenger!".toByteArray()

        val packet = processor.encrypt(
            key, "session-A", 1, message
        )

        val result = processor.decrypt(key, packet)

        assertArrayEquals(message, result)
    }

    @Test
    fun replayedMessageIsRejected() {
        val processor = SecureMessageProcessor()
        val key = randomKey()

        val packet = processor.encrypt(
            key, "session-A", 1,
            "Maxfiy xabar".toByteArray()
        )

        assertNotNull(processor.decrypt(key, packet))
        assertNull(processor.decrypt(key, packet))
    }

    @Test
    fun modifiedCounterIsRejected() {
        val processor = SecureMessageProcessor()
        val key = randomKey()

        val packet = processor.encrypt(
            key, "session-A", 1,
            "Private message".toByteArray()
        )

        val modified = packet.copy(counter = 2)

        try {
            processor.decrypt(key, modified)
            fail("Modified counter must be rejected")
        } catch (expected: AEADBadTagException) {
            // Expected authentication failure.
        }
    }

    @Test
    fun modifiedSessionIdIsRejected() {
        val processor = SecureMessageProcessor()
        val key = randomKey()

        val packet = processor.encrypt(
            key, "session-A", 1,
            "Private message".toByteArray()
        )

        val modified = packet.copy(sessionId = "session-B")

        try {
            processor.decrypt(key, modified)
            fail("Modified session ID must be rejected")
        } catch (expected: AEADBadTagException) {
            // Expected authentication failure.
        }
    }
}
