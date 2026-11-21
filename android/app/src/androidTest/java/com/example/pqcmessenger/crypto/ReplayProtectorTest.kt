package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ReplayProtectorTest {

    @Test
    fun firstMessageIsAccepted() {
        val replay = ReplayProtector()

        assertTrue(replay.accept("session-A", 1))
    }

    @Test
    fun duplicateMessageIsRejected() {
        val replay = ReplayProtector()

        assertTrue(replay.accept("session-A", 1))
        assertFalse(replay.accept("session-A", 1))
    }

    @Test
    fun olderMessageIsRejected() {
        val replay = ReplayProtector()

        assertTrue(replay.accept("session-A", 5))
        assertFalse(replay.accept("session-A", 3))
        assertTrue(replay.accept("session-A", 6))
    }

    @Test
    fun sessionsAreIndependent() {
        val replay = ReplayProtector()

        assertTrue(replay.accept("session-A", 1))
        assertTrue(replay.accept("session-B", 1))

        assertFalse(replay.accept("session-A", 1))
        assertFalse(replay.accept("session-B", 1))

        assertTrue(replay.accept("session-A", 2))
        assertTrue(replay.accept("session-B", 2))
    }
}
