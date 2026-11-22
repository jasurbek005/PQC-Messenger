package com.example.pqcmessenger.data

import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ReplayStateDaoTest {

    private val context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext

    private val databaseName = "replay_state_test.db"

    @After
    fun cleanup() {
        context.deleteDatabase(databaseName)
    }

    private fun openDatabase(): AppDatabase {
        return Room.databaseBuilder(
            context,
            AppDatabase::class.java,
            databaseName
        ).addMigrations(
            com.example.pqcmessenger.data.migration.MIGRATION_1_2,
            com.example.pqcmessenger.data.migration.MIGRATION_2_3
        ).build()
    }

    @Test
    fun rejectsDuplicateAndOldCounters() = runBlocking {
        val db = openDatabase()

        try {
            val dao = db.replayStateDao()

            assertTrue(dao.acceptCounter("session-A", 1))
            assertFalse(dao.acceptCounter("session-A", 1))
            assertTrue(dao.acceptCounter("session-A", 2))
            assertFalse(dao.acceptCounter("session-A", 1))

            assertEquals(
                2L,
                dao.getLastCounter("session-A")
            )
        } finally {
            db.close()
        }
    }

    @Test
    fun counterSurvivesDatabaseReopen() = runBlocking {
        val firstDb = openDatabase()

        try {
            assertTrue(
                firstDb.replayStateDao()
                    .acceptCounter("session-B", 10)
            )
        } finally {
            firstDb.close()
        }

        val secondDb = openDatabase()

        try {
            val dao = secondDb.replayStateDao()

            assertFalse(dao.acceptCounter("session-B", 10))
            assertFalse(dao.acceptCounter("session-B", 9))
            assertTrue(dao.acceptCounter("session-B", 11))
        } finally {
            secondDb.close()
        }
    }

    @Test
    fun sessionsHaveIndependentCounters() = runBlocking {
        val db = openDatabase()

        try {
            val dao = db.replayStateDao()

            assertTrue(dao.acceptCounter("session-C", 5))
            assertTrue(dao.acceptCounter("session-D", 1))

            assertFalse(dao.acceptCounter("session-C", 4))
            assertTrue(dao.acceptCounter("session-D", 2))

            assertEquals(5L, dao.getLastCounter("session-C"))
            assertEquals(2L, dao.getLastCounter("session-D"))
        } finally {
            db.close()
        }
    }
}
