package com.example.pqcmessenger.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction

@Dao
interface ReplayStateDao {
    // Synchronous insert for the verified M1 callback on a worker thread.
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    fun claimHandshake(state: ReplayStateEntity): Long


    @Transaction
    suspend fun acceptCounter(
        sessionId: String,
        counter: Long
    ): Boolean {
        require(sessionId.isNotBlank())
        require(counter >= 0)

        val inserted = insertIfAbsent(
            ReplayStateEntity(sessionId, counter)
        )

        if (inserted != -1L) {
            return true
        }

        return advanceIfGreater(sessionId, counter) == 1
    }



    @Query("""
        SELECT lastCounter
        FROM replay_states
        WHERE sessionId = :sessionId
        LIMIT 1
    """)
    suspend fun getLastCounter(
        sessionId: String
    ): Long?

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insertIfAbsent(
        state: ReplayStateEntity
    ): Long

    @Query("""
        UPDATE replay_states
        SET lastCounter = :counter
        WHERE sessionId = :sessionId
          AND lastCounter < :counter
    """)
    suspend fun advanceIfGreater(
        sessionId: String,
        counter: Long
    ): Int
}
