package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.*
import kotlinx.coroutines.runBlocking
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class SessionRecoveryTest {
    @Test fun restartRetiresWithoutResetting() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val name = "restart-" + UUID.randomUUID() + ".db"
        fun open() = Room.databaseBuilder(context, AppDatabase::class.java, name).build()
        try {
            val db = open()
            try {
                for (id in listOf("one", "two")) {
                    db.outgoingCounterDao().insertIfAbsent(OutgoingCounterEntity(id, 0))
                    db.replayStateDao().insertIfAbsent(ReplayStateEntity(id, -1))
                    db.sessionJournalDao().insert(SessionJournal(id, "INSTALLING"))
                }
                check(db.sessionJournalDao().finish("two") == 1)
                check(db.outgoingCounterDao().advanceCounter("two", 0, 7) == 1)
            } finally { db.close() }
            val next = open()
            try {
                check(SessionRecovery.sweep(next) == RecoveryReport(1, 1))
                check(SessionRecovery.sweep(next) == RecoveryReport(0, 0))
                check(next.sessionJournalDao().phase("one") == "ABORTED")
                check(next.sessionJournalDao().phase("two") == "RETIRED")
                check(next.sessionJournalDao().finish("one") == 0)
                val store = AndroidPqcmStore(context, next)
                check(runCatching { store.advance("two", true, 7, 8) }.isFailure)
                check(next.outgoingCounterDao().getNextCounter("two") == 7L)
            } finally { next.close() }
        } finally { context.deleteDatabase(name) }
    }
}
