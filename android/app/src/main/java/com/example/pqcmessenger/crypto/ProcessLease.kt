package com.example.pqcmessenger.crypto

import java.io.File
import java.io.RandomAccessFile
import java.nio.channels.FileLock
import java.nio.channels.OverlappingFileLockException

/**
 * Keep the file descriptor alive until process exit. Never unlink the lock file.
 * A new Activity in the current process must not retire live sessions.
 */
internal class ProcessLease<T : Any>(private val file: File) : AutoCloseable {
    private var holder: RandomAccessFile? = null
    private var lock: FileLock? = null
    private var result: T? = null
    private var closed = false
    private var starting = false

    @Synchronized
    fun acquire(startup: () -> T): T {
        check(!closed && !starting)
        result?.let {
            check(lock?.isValid == true)
            return it
        }
        starting = true
        try {
            val handle = RandomAccessFile(file, "rw")
            try {
                val lease = try {
                    handle.channel.tryLock()
                } catch (e: OverlappingFileLockException) {
                    throw IllegalStateException("Already owned", e)
                }
                checkNotNull(lease) { "Another process owns PQCM" }
                val report = startup()
                check(lease.isValid)
                holder = handle
                lock = lease
                result = report
                return report
            } catch (t: Throwable) {
                handle.close()
                throw t
            }
        } finally { starting = false }
    }

    // Test teardown only. The Android singleton is never closed during activity changes.
    @Synchronized
    override fun close() {
        check(!starting)
        closed = true
        holder?.close()
    }
}
