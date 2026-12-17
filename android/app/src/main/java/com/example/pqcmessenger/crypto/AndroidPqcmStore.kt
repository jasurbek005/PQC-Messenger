package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.room.withTransaction
import com.example.pqcmessenger.data.DatabaseProvider
import com.example.pqcmessenger.data.AppDatabase
import com.example.pqcmessenger.data.OutgoingCounterEntity
import com.example.pqcmessenger.data.ReplayStateEntity
import com.example.pqcmessenger.data.SessionJournal
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.security.MessageDigest

/** New sessions only. No reload by SID. Call outside any caller-owned transaction. */
internal class AndroidPqcmStore(
    context: Context,
    private val db: AppDatabase = DatabaseProvider.getDatabase(context.applicationContext)
) : PqcmSession.Store {
    private val storage = DirectionalSessionKeyStorage.forPqcm(context)
    private val outgoingDao = db.outgoingCounterDao()
    private val incomingDao = db.replayStateDao()
    private val journal = db.sessionJournalDao()

    override suspend fun installNew(
        id: String, role: PqcmV1.Role, send: ByteArray, receive: ByteArray
    ) {
        check(!db.inTransaction())
        // Claim both rows first. A crash or storage failure burns this SID.
        // Never compensate by deleting a claim or resetting a counter.
        db.withTransaction {
            check(outgoingDao.insertIfAbsent(OutgoingCounterEntity(id, 0)) != -1L)
            check(incomingDao.insertIfAbsent(ReplayStateEntity(id, -1)) != -1L)
            journal.insert(SessionJournal(id, "INSTALLING"))
        }
        withContext(Dispatchers.IO) {
            val direction = when (role) {
                PqcmV1.Role.INITIATOR -> DirectionalSessionKeyManager.Role.INITIATOR
                PqcmV1.Role.RESPONDER -> DirectionalSessionKeyManager.Role.RESPONDER
            }
            storage.save(DirectionalSessionKeyManager.DirectionalKeys(id, direction, send, receive))
            val saved = checkNotNull(storage.load(id))
            try {
                check(saved.role == direction)
                check(MessageDigest.isEqual(saved.sendKey, send))
                check(MessageDigest.isEqual(saved.receiveKey, receive))
            } finally {
                saved.sendKey.fill(0)
                saved.receiveKey.fill(0)
            }
        }
        // A file alone cannot make the session usable. This statement checks
        // both initial counter values and commits before publication.
        db.withTransaction { check(journal.finish(id) == 1) }
    }

    override suspend fun advance(id: String, outgoing: Boolean, expected: Long, next: Long) {
        check(!db.inTransaction())
        check(next > expected)
        db.withTransaction {
            check(journal.phase(id) == "INSTALLED")
            if (outgoing) {
                check(outgoingDao.advanceCounter(id, expected, next) == 1)
            } else {
                check(incomingDao.getLastCounter(id) == expected)
                check(incomingDao.advanceIfGreater(id, next) == 1)
            }
        }
    }
}
