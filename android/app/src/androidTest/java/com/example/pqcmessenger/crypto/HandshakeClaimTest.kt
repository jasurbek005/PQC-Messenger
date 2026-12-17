package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.AppDatabase
import com.example.pqcmessenger.data.ReplayStateEntity
import java.util.UUID
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class HandshakeClaimTest {
    @Test fun duplicateFailsAfterRoomReopen() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val name = "claim-test-" + UUID.randomUUID() + ".db"
        fun open() = Room.databaseBuilder(context, AppDatabase::class.java, name).build()
        val row = ReplayStateEntity("pqch1:" + "a".repeat(64), Long.MAX_VALUE)
        try {
            val first = open()
            try { check(first.replayStateDao().claimHandshake(row) != -1L) }
            finally { first.close() }
            val second = open()
            try {
                val dao = second.replayStateDao()
                check(dao.claimHandshake(row) == -1L)
                check(dao.claimHandshake(row.copy(sessionId = "pqcm1:" + "a".repeat(64))) != -1L)
            } finally { second.close() }
        } finally { context.deleteDatabase(name) }
    }
}
