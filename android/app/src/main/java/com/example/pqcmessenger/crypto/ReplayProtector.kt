package com.example.pqcmessenger.crypto

class ReplayProtector {

    private val lastSeen = mutableMapOf<String, Long>()

    @Synchronized
    fun isFresh(sessionId: String, counter: Long): Boolean {
        require(sessionId.isNotBlank())
        require(counter >= 0)

        val previous = lastSeen[sessionId] ?: -1L
        return counter > previous
    }

    @Synchronized
    fun accept(sessionId: String, counter: Long): Boolean {
        if (!isFresh(sessionId, counter)) {
            return false
        }

        lastSeen[sessionId] = counter
        return true
    }
}
