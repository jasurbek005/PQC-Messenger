package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SecureSessionManagerTest {

    private val context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext



    @Test
    fun concurrentManagersCanCreateAndCloseSession() {
        val creator = SecureSessionManager(context)
        val closer = SecureSessionManager(context)
        val id = "test-concurrent-create-close"
        val executor = java.util.concurrent.Executors.newFixedThreadPool(2)
        val created = java.util.concurrent.CountDownLatch(1)

        creator.closeSession(id)

        try {
            val createTask = executor.submit {
                try {
                    creator.createSession(
                        id,
                        ByteArray(32) { 31 },
                        ByteArray(32) { 41 }
                    )
                } finally {
                    created.countDown()
                }
            }

            val closeTask = executor.submit<Boolean> {
                check(created.await(
                    30,
                    java.util.concurrent.TimeUnit.SECONDS
                ))
                closer.closeSession(id)
            }

            createTask.get(
                30,
                java.util.concurrent.TimeUnit.SECONDS
            )

            org.junit.Assert.assertTrue(
                closeTask.get(
                    30,
                    java.util.concurrent.TimeUnit.SECONDS
                )
            )

            org.junit.Assert.assertNull(
                creator.loadSession(id)
            )
        } finally {
            executor.shutdownNow()
            creator.closeSession(id)
        }
    }

    @Test
    fun concurrentSessionCreationAllowsOnlyOne() {
        val manager = SecureSessionManager(context)
        val id = "test-concurrent-session-creation"
        val executor = java.util.concurrent.Executors.newFixedThreadPool(10)
        val start = java.util.concurrent.CountDownLatch(1)

        manager.closeSession(id)

        try {
            val tasks = (0 until 10).map { index ->
                executor.submit<ByteArray?> {
                    start.await()

                    try {
                        manager.createSession(
                            id,
                            ByteArray(32) { (index + 1).toByte() },
                            ByteArray(32) { 42 }
                        ).key
                    } catch (_: IllegalStateException) {
                        null
                    }
                }
            }

            start.countDown()

            val successfulKeys = tasks.mapNotNull {
                it.get(30, java.util.concurrent.TimeUnit.SECONDS)
            }

            org.junit.Assert.assertEquals(1, successfulKeys.size)
            org.junit.Assert.assertArrayEquals(
                successfulKeys.single(),
                manager.loadSession(id)
            )
        } finally {
            start.countDown()
            executor.shutdownNow()
            manager.closeSession(id)
        }
    }

    @Test
    fun sessionCanBeCreatedAndLoaded() {
        val manager = SecureSessionManager(context)
        val id = "test-lifecycle-create"
        val secret = ByteArray(32) { it.toByte() }
        val salt = ByteArray(32) { (it + 1).toByte() }

        try {
            val session = manager.createSession(
                id, secret, salt
            )

            assertEquals(id, session.sessionId)

            assertArrayEquals(
                session.key,
                manager.loadSession(id)
            )

            val reopened = SecureSessionManager(context)

            assertArrayEquals(
                session.key,
                reopened.loadSession(id)
            )
        } finally {
            manager.closeSession(id)
        }
    }

    @Test
    fun closedSessionCannotBeLoaded() {
        val manager = SecureSessionManager(context)
        val id = "test-lifecycle-close"

        try {
            manager.createSession(
                id,
                ByteArray(32) { 7 },
                ByteArray(32) { 9 }
            )

            assertTrue(manager.closeSession(id))
            assertNull(manager.loadSession(id))
        } finally {
            manager.closeSession(id)
        }
    }

    @Test
    fun differentSessionIdsProduceDifferentKeys() {
        val manager = SecureSessionManager(context)
        val secret = ByteArray(32) { 3 }
        val salt = ByteArray(32) { 5 }
        val idA = "test-lifecycle-A"
        val idB = "test-lifecycle-B"

        try {
            val a = manager.createSession(
                idA, secret, salt
            )

            val b = manager.createSession(
                idB, secret, salt
            )

            assertFalse(a.key.contentEquals(b.key))
        } finally {
            manager.closeSession(idA)
            manager.closeSession(idB)
        }
    }

    @Test
    fun duplicateSessionIdIsRejected() {
        val manager = SecureSessionManager(context)
        val id = "test-lifecycle-duplicate"

        try {
            val original = manager.createSession(
                id,
                ByteArray(32) { 11 },
                ByteArray(32) { 21 }
            )

            try {
                manager.createSession(
                    id,
                    ByteArray(32) { 12 },
                    ByteArray(32) { 22 }
                )
                fail("Duplicate session ID must be rejected")
            } catch (_: IllegalStateException) {
            }

            assertArrayEquals(
                original.key,
                manager.loadSession(id)
            )
        } finally {
            manager.closeSession(id)
        }
    }

}
