package com.example.pqcmessenger.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction

@Dao
interface OutgoingCounterDao {

    @Transaction
    suspend fun allocateCounter(sessionId: String): Long {
        require(sessionId.isNotBlank())

        insertIfAbsent(
            OutgoingCounterEntity(
                sessionId = sessionId,
                nextCounter = 0L
            )
        )

        val counter = getNextCounter(sessionId)
            ?: error("Outgoing counter not found")

        check(counter >= 0 && counter < Long.MAX_VALUE) {
            "Outgoing counter exhausted"
        }

        check(
            advanceCounter(
                sessionId,
                counter,
                counter + 1
            ) == 1
        ) {
            "Outgoing counter update failed"
        }

        return counter
    }

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insertIfAbsent(
        state: OutgoingCounterEntity
    ): Long

    @Query("""
        SELECT nextCounter
        FROM outgoing_counters
        WHERE sessionId = :sessionId
        LIMIT 1
    """)
    suspend fun getNextCounter(
        sessionId: String
    ): Long?

    @Query("""
        UPDATE outgoing_counters
        SET nextCounter = :next
        WHERE sessionId = :sessionId
          AND nextCounter = :expected
    """)
    suspend fun advanceCounter(
        sessionId: String,
        expected: Long,
        next: Long
    ): Int
}
