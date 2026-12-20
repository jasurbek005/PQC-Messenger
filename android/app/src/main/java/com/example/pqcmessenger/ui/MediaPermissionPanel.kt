package com.example.pqcmessenger.ui

import android.app.Activity
import com.example.pqcmessenger.crypto.MailStore
import com.example.pqcmessenger.media.MediaDownload
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Contact-bound grants stay on the wire. Only an open chat starts new downloads. */
internal class MediaPermissionPanel(
    private val host: Activity, private val scope: CoroutineScope
) {
    var onTransfer: () -> Unit = {}
    private var job: Job? = null

    fun bind(value: MailStore) {
        unbind()
        job = scope.launch {
            var pending = 0
            var failures = 0
            while (isActive && !host.isFinishing && !host.isDestroyed) {
                try {
                    val state = withContext(Dispatchers.IO) {
                        rounds.withLock {
                            if (!value.mediaPermissions().enabled) value.mediaOptIn(true)
                            val before = value.mediaPermissions()
                            if (before.sendingUntil == null || before.receivingUntil == null)
                                value.refreshMediaPermissions()
                            else before
                        }
                    }
                    val ready = state.sendingUntil != null && state.receivingUntil != null
                    if (state.receivingUntil != null) {
                        val items = value.mediaInbox()
                        for (item in items) {
                            ensureActive()
                            if (host.isFinishing || host.isDestroyed) return@launch
                            val result = value.decideMedia(item, MediaDownload.Decision.ACCEPT)
                            ensureActive()
                            if (result == MediaDownload.Outcome.RECEIPT_ACKNOWLEDGED) {
                                onTransfer()
                            }
                        }
                    }
                    failures = 0
                    pending = if (ready) 0 else (pending + 1).coerceAtMost(6)
                    delay(MediaTiming.next(pending,0))
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    failures = (failures + 1).coerceAtMost(4)
                    delay(MediaTiming.next(pending,failures))
                }
            }
        }
    }

    fun unbind() {
        job?.cancel()
        job = null
    }

    private companion object { val rounds = Mutex() }
}

internal object MediaTiming {
    fun next(pending: Int, failures: Int): Long = when {
        failures > 0 -> 15_000L shl (failures - 1).coerceAtMost(3)
        pending == 0 -> 20_000L
        pending <= 3 -> 4_000L
        pending <= 5 -> 15_000L
        else -> 90_000L
    }
}
