package com.example.pqcmessenger.crypto

import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

class ProcessLeaseTest {
    @get:Rule val dir = TemporaryFolder()

    @Test fun onlyFirstCallerSweeps() {
        val calls = AtomicInteger()
        val pool = Executors.newFixedThreadPool(4)
        val lease = ProcessLease<Int>(dir.newFile())
        try {
            val jobs = List(16) { pool.submit(Callable { lease.acquire { calls.incrementAndGet() } }) }
            check(jobs.all { it.get() == 1 })
            check(calls.get() == 1)
        } finally { pool.shutdownNow(); lease.close() }
    }

    @Test fun failedSweepCanRetryWithoutCachingFailure() {
        val lease = ProcessLease<Int>(dir.newFile())
        try {
            check(runCatching { lease.acquire { error("storage failure") } }.isFailure)
            check(lease.acquire { 7 } == 7)
            check(lease.acquire { error("second sweep") } == 7)
        } finally { lease.close() }
    }

    @Test fun exclusiveUntilRelease() {
        val path = dir.newFile()
        val a = ProcessLease<Int>(path)
        val b = ProcessLease<Int>(path)
        var entered = false
        try {
            a.acquire { 1 }
            check(runCatching { b.acquire { entered = true; 2 } }.isFailure)
            check(!entered)
            a.close()
            check(b.acquire { 2 } == 2)
            check(runCatching { a.acquire { 3 } }.isFailure)
        } finally { a.close(); b.close() }
    }
}
