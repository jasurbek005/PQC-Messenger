package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.pqcmessenger.data.AppDatabase
import com.example.pqcmessenger.data.ReplayStateEntity
import java.security.SecureRandom
import java.util.UUID
import kotlinx.coroutines.runBlocking
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PqcmStoreTest {
    private suspend fun rejected(action: suspend () -> Unit) {
        try { action() } catch (_: IllegalStateException) { return }
        error("Store accepted a conflicting write")
    }

    @Test
    fun installAndRefuseCounterReset() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val db = Room.inMemoryDatabaseBuilder(context, AppDatabase::class.java).build()
        val store = AndroidPqcmStore(context, db)
        val vault = DirectionalSessionKeyStorage.forPqcm(context)
        val id = "pqcm-test:" + UUID.randomUUID()
        val conflict = id + ":conflict"
        val rng = SecureRandom()
        val send = ByteArray(32).also(rng::nextBytes)
        val receive = ByteArray(32).also(rng::nextBytes)
        val role = PqcmV1.Role.INITIATOR
        try {
            // The second insert conflicts. The first insert must roll back.
            db.replayStateDao().insertIfAbsent(ReplayStateEntity(conflict, 9L))
            rejected { store.installNew(conflict, role, send, receive) }
            check(db.outgoingCounterDao().getNextCounter(conflict) == null)
            check(vault.load(conflict) == null)

            store.installNew(id, role, send, receive)
            check(DirectionalSessionKeyStorage(context).load(id) == null)
            store.advance(id, true, 0, 1)
            store.advance(id, false, -1, 6)
            rejected { store.advance(id, true, 0, 1) }
            rejected { store.advance(id, false, -1, 7) }
            rejected { store.installNew(id, role, send, receive) }
            check(db.outgoingCounterDao().getNextCounter(id) == 1L)
            check(db.replayStateDao().getLastCounter(id) == 6L)
        } finally {
            send.fill(0)
            receive.fill(0)
            db.close()
            vault.delete(id)
            vault.delete(conflict)
        }
    }
}
