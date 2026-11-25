package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.MessageDigest
import java.util.UUID
import javax.crypto.AEADBadTagException

@RunWith(AndroidJUnit4::class)
class DirectionalSessionKeyStorageTest {

    private val context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext

    private val manager = DirectionalSessionKeyManager()

    private fun newId(): String =
        "directional-storage-${UUID.randomUUID()}"

    private fun keys(
        id: String,
        role: DirectionalSessionKeyManager.Role =
            DirectionalSessionKeyManager.Role.INITIATOR
    ): DirectionalSessionKeyManager.DirectionalKeys =
        manager.derive(
            id,
            ByteArray(32) { it.toByte() },
            ByteArray(32) { (it + 32).toByte() },
            role
        )

    private fun fileFor(id: String): File {
        val name = MessageDigest.getInstance("SHA-256")
            .digest(id.toByteArray(Charsets.UTF_8))
            .joinToString("") {
                "%02x".format(it.toInt() and 0xff)
            }

        return File(
            context.noBackupFilesDir,
            "directional_session_keys/$name.key"
        )
    }

    private fun assertKeys(
        expected: DirectionalSessionKeyManager.DirectionalKeys,
        actual: DirectionalSessionKeyManager.DirectionalKeys?
    ) {
        assertNotNull(actual)
        val restored = requireNotNull(actual)

        assertEquals(expected.sessionId, restored.sessionId)
        assertEquals(expected.role, restored.role)
        assertArrayEquals(expected.sendKey, restored.sendKey)
        assertArrayEquals(expected.receiveKey, restored.receiveKey)
    }

    @Test
    fun saveAndRestoreBothKeys() {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)
        val original = keys(id)

        try {
            storage.save(original)

            assertKeys(original, storage.load(id))

            val reopened = DirectionalSessionKeyStorage(context)
            assertKeys(original, reopened.load(id))
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun responderRoleIsPreserved() {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)

        val original = keys(
            id,
            DirectionalSessionKeyManager.Role.RESPONDER
        )

        try {
            storage.save(original)
            assertKeys(original, storage.load(id))
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun sessionsRemainIndependent() {
        val a = newId()
        val b = newId()
        val storage = DirectionalSessionKeyStorage(context)

        try {
            val first = keys(a)
            val second = keys(b)

            storage.save(first)
            storage.save(second)

            assertKeys(first, storage.load(a))
            assertKeys(second, storage.load(b))

            assertFalse(
                first.sendKey.contentEquals(second.sendKey)
            )

            assertTrue(storage.delete(a))
            assertNull(storage.load(a))
            assertKeys(second, storage.load(b))
        } finally {
            storage.delete(a)
            storage.delete(b)
        }
    }

    @Test
    fun duplicateSessionCannotOverwriteKeys() {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)
        val original = keys(id)

        try {
            storage.save(original)

            try {
                storage.save(
                    keys(
                        id,
                        DirectionalSessionKeyManager.Role.RESPONDER
                    )
                )
                fail("Duplicate session must be rejected")
            } catch (_: IllegalStateException) {
            }

            assertKeys(original, storage.load(id))
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun encryptedRecordHasExpectedFormat() {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)
        val original = keys(id)

        try {
            storage.save(original)

            val file = fileFor(id)
            assertTrue(file.exists())

            val encrypted = file.readBytes()

            assertEquals(94, encrypted.size)

            assertFalse(
                encrypted.toList()
                    .windowed(32)
                    .any { it == original.sendKey.toList() }
            )

            assertFalse(
                encrypted.toList()
                    .windowed(32)
                    .any { it == original.receiveKey.toList() }
            )
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun tamperedRecordFailsAuthentication() {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)

        try {
            storage.save(keys(id))

            val file = fileFor(id)
            val encrypted = file.readBytes()

            encrypted[encrypted.lastIndex] =
                (encrypted.last().toInt() xor 1).toByte()

            file.writeBytes(encrypted)

            try {
                storage.load(id)
                fail("Tampered record must be rejected")
            } catch (_: AEADBadTagException) {
            }
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun copiedRecordCannotBeLoadedUnderAnotherSession() {
        val a = newId()
        val b = newId()
        val storage = DirectionalSessionKeyStorage(context)

        try {
            storage.save(keys(a))

            fileFor(a).copyTo(fileFor(b))

            try {
                storage.load(b)
                fail("Session binding must reject copied record")
            } catch (_: AEADBadTagException) {
            }
        } finally {
            storage.delete(a)
            storage.delete(b)
        }
    }

    @Test
    fun invalidKeysAreRejected() {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)
        val original = keys(id)

        val invalid = listOf(
            original.copy(sendKey = ByteArray(31)),
            original.copy(receiveKey = ByteArray(33)),
            original.copy(
                receiveKey = original.sendKey.copyOf()
            )
        )

        try {
            invalid.forEach { record ->
                try {
                    storage.save(record)
                    fail("Invalid keys must be rejected")
                } catch (_: IllegalArgumentException) {
                }

                assertNull(storage.load(id))
            }
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun deletedSessionCannotBeLoaded() {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)

        try {
            storage.save(keys(id))
            assertNotNull(storage.load(id))

            assertTrue(storage.delete(id))
            assertNull(storage.load(id))
            assertFalse(fileFor(id).exists())
        } finally {
            storage.delete(id)
        }
    }

    @Test
    fun concurrentCreationAcceptsOnlyOneWriter() = runBlocking {
        val id = newId()
        val storage = DirectionalSessionKeyStorage(context)

        try {
            val candidates = (1..10).map { index ->
                manager.derive(
                    id,
                    ByteArray(32) { index.toByte() },
                    ByteArray(32) { (it + 32).toByte() },
                    DirectionalSessionKeyManager.Role.INITIATOR
                )
            }

            val results = candidates.map { candidate ->
                async(Dispatchers.IO) {
                    try {
                        DirectionalSessionKeyStorage(context)
                            .save(candidate)

                        candidate
                    } catch (_: IllegalStateException) {
                        null
                    }
                }
            }.awaitAll().filterNotNull()

            assertEquals(1, results.size)
            assertKeys(results.single(), storage.load(id))
        } finally {
            storage.delete(id)
        }
    }
}
