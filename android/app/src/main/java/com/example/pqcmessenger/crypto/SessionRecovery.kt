package com.example.pqcmessenger.crypto

import android.content.Context
import com.example.pqcmessenger.data.AppDatabase
import java.io.File
import java.util.concurrent.Callable

internal data class RecoveryReport(val aborted: Int, val retired: Int)

internal object SessionRecovery {
    private var lease: ProcessLease<RecoveryReport>? = null
    private var owner: AppDatabase? = null

    // Called on a worker before the first Android coordinator of this process.
    @Synchronized
    fun prepare(context: Context, db: AppDatabase): RecoveryReport {
        check(owner == null || owner === db)
        check(!db.inTransaction())
        val process = lease ?: ProcessLease<RecoveryReport>(
            File(context.applicationContext.noBackupFilesDir, "pqcm-v1.lock")
        ).also { lease = it }
        val report = process.acquire { sweep(db) }
        owner = db
        return report
    }

    internal fun sweep(db: AppDatabase): RecoveryReport {
        check(!db.inTransaction())
        return db.runInTransaction(Callable {
            val journal = db.sessionJournalDao()
            check(journal.invalidRows() == 0) { "Inconsistent PQCM journal" }
            RecoveryReport(journal.abortInterrupted(), journal.retirePrevious())
        })
    }
}
