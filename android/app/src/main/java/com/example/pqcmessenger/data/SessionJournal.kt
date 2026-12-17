package com.example.pqcmessenger.data

import androidx.room.Dao
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.PrimaryKey
import androidx.room.Query

/** Never use this table as authorization to restore a traffic session. */
@Entity(tableName = "pqcm_sessions")
data class SessionJournal(
    @PrimaryKey val sessionId: String,
    val phase: String
)

@Dao
interface SessionJournalDao {
    @Insert
    suspend fun insert(entry: SessionJournal)

    @Query("SELECT phase FROM pqcm_sessions WHERE sessionId = :id")
    suspend fun phase(id: String): String?

    @Query("""
        UPDATE pqcm_sessions SET phase = 'INSTALLED'
        WHERE sessionId = :id AND phase = 'INSTALLING'
        AND EXISTS (SELECT 1 FROM outgoing_counters WHERE sessionId = :id AND nextCounter = 0)
        AND EXISTS (SELECT 1 FROM replay_states WHERE sessionId = :id AND lastCounter = -1)
    """)
    suspend fun finish(id: String): Int

    // Startup only, under the process lease and a single Room transaction.
    @Query("""
        SELECT COUNT(*) FROM pqcm_sessions AS j
        WHERE j.phase NOT IN ('INSTALLING','INSTALLED','ABORTED','RETIRED')
        OR (j.phase IN ('INSTALLING','INSTALLED') AND (
          NOT EXISTS (SELECT 1 FROM outgoing_counters AS o WHERE o.sessionId = j.sessionId
            AND o.nextCounter BETWEEN 0 AND 16777216
            AND (j.phase = 'INSTALLED' OR o.nextCounter = 0))
          OR NOT EXISTS (SELECT 1 FROM replay_states AS r WHERE r.sessionId = j.sessionId
            AND r.lastCounter BETWEEN -1 AND 16777215
            AND (j.phase = 'INSTALLED' OR r.lastCounter = -1))
        ))
    """)
    fun invalidRows(): Int

    @Query("UPDATE pqcm_sessions SET phase = 'ABORTED' WHERE phase = 'INSTALLING'")
    fun abortInterrupted(): Int

    @Query("UPDATE pqcm_sessions SET phase = 'RETIRED' WHERE phase = 'INSTALLED'")
    fun retirePrevious(): Int
}
