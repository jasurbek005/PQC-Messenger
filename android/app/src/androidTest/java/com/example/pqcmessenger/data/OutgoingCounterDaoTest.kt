package com.example.pqcmessenger.data

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import android.content.Context
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.Dispatchers
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class OutgoingCounterDaoTest {

    @Test
    fun countersIncreaseAndRemainIndependent() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context,
            AppDatabase::class.java
        ).build()

        try {
            val dao = db.outgoingCounterDao()

            assertEquals(0L, dao.allocateCounter("session-A"))
            assertEquals(1L, dao.allocateCounter("session-A"))
            assertEquals(2L, dao.allocateCounter("session-A"))

            assertEquals(0L, dao.allocateCounter("session-B"))
            assertEquals(1L, dao.allocateCounter("session-B"))

            assertEquals(3L, dao.allocateCounter("session-A"))
        } finally {
            db.close()
        }
    }

    @Test
    fun counterSurvivesDatabaseReopen() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val name = "outgoing-counter-test.db"

        context.deleteDatabase(name)

        try {
            val first = Room.databaseBuilder(
                context,
                AppDatabase::class.java,
                name
            ).build()

            try {
                assertEquals(
                    0L,
                    first.outgoingCounterDao()
                        .allocateCounter("persistent-session")
                )
            } finally {
                first.close()
            }

            val second = Room.databaseBuilder(
                context,
                AppDatabase::class.java,
                name
            ).build()

            try {
                assertEquals(
                    1L,
                    second.outgoingCounterDao()
                        .allocateCounter("persistent-session")
                )
            } finally {
                second.close()
            }
        } finally {
            context.deleteDatabase(name)
        }
    }

    @Test
    fun concurrentAllocationsAreUnique() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<Context>()

        val db = Room.inMemoryDatabaseBuilder(
            context,
            AppDatabase::class.java
        ).build()

        try {
            val dao = db.outgoingCounterDao()

            val counters = (1..100).map {
                async(Dispatchers.IO) {
                    dao.allocateCounter("concurrent-session")
                }
            }.awaitAll()

            assertEquals(100, counters.toSet().size)
            assertEquals((0L..99L).toList(), counters.sorted())

            assertEquals(
                100L,
                dao.allocateCounter("concurrent-session")
            )
        } finally {
            db.close()
        }
    }

}
