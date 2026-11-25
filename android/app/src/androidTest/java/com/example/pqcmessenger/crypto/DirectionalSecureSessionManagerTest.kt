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
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class DirectionalSecureSessionManagerTest {

    private val context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext

    private val secret = ByteArray(32) { it.toByte() }
    private val salt = ByteArray(32) { (it + 32).toByte() }

    private fun newId(): String =
        "directional-session-${UUID.randomUUID()}"

    private fun create(
        manager: DirectionalSecureSessionManager,
        id: String,
        role: DirectionalSessionKeyManager.Role =
            DirectionalSessionKeyManager.Role.INITIATOR
    ): DirectionalSessionKeyManager.DirectionalKeys {
        return manager.createSession(
            id, secret, salt, role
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
    fun createSessionStoresDirectionalKeys() {
        val manager = DirectionalSecureSessionManager(context)
        val id = newId()

        try {
            val keys = create(manager, id)

            assertEquals(32, keys.sendKey.size)
            assertEquals(32, keys.receiveKey.size)

            assertFalse(
                keys.sendKey.contentEquals(keys.receiveKey)
            )

            assertKeys(keys, manager.loadSession(id))
        } finally {
            manager.closeSession(id)
        }
    }

    @Test
    fun sessionSurvivesManagerRecreation() {
        val manager = DirectionalSecureSessionManager(context)
        val id = newId()

        try {
            val original = create(manager, id)

            val reopened =
                DirectionalSecureSessionManager(context)

            assertKeys(original, reopened.loadSession(id))
        } finally {
            manager.closeSession(id)
        }
    }

    @Test
    fun closedSessionCannotBeLoaded() {
        val manager = DirectionalSecureSessionManager(context)
        val id = newId()

        try {
            create(manager, id)

            assertNotNull(manager.loadSession(id))
            assertTrue(manager.closeSession(id))
            assertNull(manager.loadSession(id))
        } finally {
            manager.closeSession(id)
        }
    }

    @Test
    fun duplicateSessionIsRejected() {
        val manager = DirectionalSecureSessionManager(context)
        val id = newId()

        try {
            val original = create(manager, id)

            try {
                create(
                    manager,
                    id,
                    DirectionalSessionKeyManager.Role.RESPONDER
                )
                fail("Duplicate session must be rejected")
            } catch (_: IllegalStateException) {
            }

            assertKeys(original, manager.loadSession(id))
        } finally {
            manager.closeSession(id)
        }
    }

    @Test
    fun sessionsRemainIndependent() {
        val manager = DirectionalSecureSessionManager(context)

        val firstId = newId()
        val secondId = newId()

        try {
            val first = create(manager, firstId)
            val second = create(manager, secondId)

            assertFalse(
                first.sendKey.contentEquals(second.sendKey)
            )

            assertFalse(
                first.receiveKey.contentEquals(second.receiveKey)
            )

            assertTrue(manager.closeSession(firstId))
            assertNull(manager.loadSession(firstId))

            assertKeys(second, manager.loadSession(secondId))
        } finally {
            manager.closeSession(firstId)
            manager.closeSession(secondId)
        }
    }

    @Test
    fun responderRoleIsPreserved() {
        val manager = DirectionalSecureSessionManager(context)
        val id = newId()

        try {
            val original = create(
                manager,
                id,
                DirectionalSessionKeyManager.Role.RESPONDER
            )

            val restored = manager.loadSession(id)

            assertEquals(
                DirectionalSessionKeyManager.Role.RESPONDER,
                restored?.role
            )

            assertKeys(original, restored)
        } finally {
            manager.closeSession(id)
        }
    }

    @Test
    fun concurrentCreationAllowsOnlyOneSession() = runBlocking {
        val manager = DirectionalSecureSessionManager(context)
        val id = newId()

        try {
            val results = (1..10).map { index ->
                async(Dispatchers.IO) {
                    try {
                        DirectionalSecureSessionManager(context)
                            .createSession(
                                id,
                                ByteArray(32) { index.toByte() },
                                salt,
                                DirectionalSessionKeyManager.Role.INITIATOR
                            )
                    } catch (_: IllegalStateException) {
                        null
                    }
                }
            }.awaitAll().filterNotNull()

            assertEquals(1, results.size)

            assertKeys(
                results.single(),
                manager.loadSession(id)
            )
        } finally {
            manager.closeSession(id)
        }
    }
}
