package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.MessageDigest

@RunWith(AndroidJUnit4::class)
class SessionKeyStorageTest {

    private val context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext

    @Test
    fun keyCanBeSavedAndRestored() {
        val storage = SessionKeyStorage(context)
        val id = "test-storage-001"
        val key = ByteArray(32) { it.toByte() }

        try {
            storage.save(id, key)

            assertArrayEquals(
                key,
                storage.load(id)
            )

            val reopened = SessionKeyStorage(context)

            assertArrayEquals(
                key,
                reopened.load(id)
            )
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun deletedKeyCannotBeLoaded() {
        val storage = SessionKeyStorage(context)
        val id = "test-storage-delete"
        val key = ByteArray(32) { (it + 1).toByte() }

        storage.save(id, key)

        assertTrue(storage.delete(id))
        assertNull(storage.load(id))
    }

    @Test
    fun storedFileDoesNotContainPlaintextKey() {
        val storage = SessionKeyStorage(context)
        val id = "test-storage-encrypted"
        val key = ByteArray(32) { (it + 5).toByte() }

        try {
            storage.save(id, key)

            val digest = MessageDigest
                .getInstance("SHA-256")
                .digest(id.toByteArray())

            val filename = digest.joinToString("") {
                "%02x".format(it.toInt() and 0xff)
            } + ".key"

            val file = File(
                context.filesDir,
                "session_keys/$filename"
            )

            assertTrue(file.exists())

            val stored = file.readBytes()

            assertFalse(
                stored.contentEquals(key)
            )

            assertTrue(stored.size >= 60)
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun tamperedStoredKeyFailsAuthentication() {
        val storage = SessionKeyStorage(context)
        val id = "test-storage-tampered"
        val key = ByteArray(32) { (it + 7).toByte() }

        val digest = MessageDigest.getInstance("SHA-256")
            .digest(id.toByteArray(Charsets.UTF_8))

        val filename = digest.joinToString("") {
            "%02x".format(it.toInt() and 0xff)
        } + ".key"

        val file = File(
            context.filesDir,
            "session_keys/$filename"
        )

        try {
            storage.save(id, key)

            val encrypted = file.readBytes()
            encrypted[encrypted.lastIndex] =
                (encrypted.last().toInt() xor 1).toByte()

            file.writeBytes(encrypted)

            try {
                storage.load(id)
                fail("Tampered key must fail authentication")
            } catch (_: javax.crypto.AEADBadTagException) {
            }
        } finally {
            storage.delete(id)
        }
    }


    @Test
    fun interruptedWriteRestoresPreviousKey() {
        val storage = SessionKeyStorage(context)
        val id = "test-storage-interrupted"
        val originalKey = ByteArray(32) {
            (it + 11).toByte()
        }

        val digest = MessageDigest.getInstance("SHA-256")
            .digest(id.toByteArray(Charsets.UTF_8))

        val filename = digest.joinToString("") {
            "%02x".format(it.toInt() and 0xff)
        } + ".key"

        val file = File(
            context.filesDir,
            "session_keys/$filename"
        )

        try {
            storage.save(id, originalKey)

            val atomicFile = android.util.AtomicFile(file)
            val stream = atomicFile.startWrite()

            stream.write(ByteArray(64) { 0x42.toByte() })
            stream.flush()
            stream.close()

            val reopened = SessionKeyStorage(context)

            assertArrayEquals(
                originalKey,
                reopened.load(id)
            )
        } finally {
            storage.delete(id)
        }
    }

}
