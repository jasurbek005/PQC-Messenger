package com.example.pqcmessenger.crypto

import android.content.Context
import android.os.SystemClock
import com.example.pqcmessenger.data.DatabaseProvider
import com.example.pqcmessenger.data.ReplayStateEntity

internal object AndroidHandshake {
    fun lan(context: Context, pin: IdentityVault.Pin, role: PqcmV1.Role) =
        LanLink(create(context, pin), role)

    fun create(context: Context, pin: IdentityVault.Pin): HandshakeCoordinator {
        val app = context.applicationContext
        val db = DatabaseProvider.getDatabase(app)
        SessionRecovery.prepare(app, db)
        return HandshakeCoordinator(
            AndroidIdentityVault.open(app), pin, AndroidPqcmStore(app, db),
            claimOnce = { id ->
                check(!db.inTransaction())
                db.replayStateDao().claimHandshake(ReplayStateEntity(id, Long.MAX_VALUE)) != -1L
            },
            nowMs = SystemClock::elapsedRealtime
        )
    }
}
