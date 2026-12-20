package com.example.pqcmessenger.media

import kotlinx.coroutines.*
import org.junit.Assert.*
import org.junit.Test

class MediaRecoveryTest {
    private fun b(n:Int) = ByteArray(32) { n.toByte() }
    private val grant = MediaGrants.Grant(b(50),900)
    private fun outgoing(n:Int=1) = MediaRecovery.Item(b(n),grant,null,100)
    private fun incoming(expiry:Long=500) = MediaRecovery.Item(b(2),grant,
        MediaWire.Offer(b(2),expiry,100,ByteArray(100){7}),100)
    private fun refuse(action:()->Unit) {
        try { action(); fail("Unexpected recovery") }
        catch (_: IllegalArgumentException) {}
        catch (_: IllegalStateException) {}
    }
    private fun queue() = MediaRecovery(null).apply { add(outgoing()); add(incoming()) }

    @Test fun emptyByDefault() { assertTrue(MediaRecovery(null).items().isEmpty()) }
    @Test fun restartKeepsExactConsent() {
        val q = MediaRecovery(queue().encode())
        assertTrue(q.contains(outgoing()))
        assertTrue(q.contains(incoming()))
        assertArrayEquals(incoming().offer().manifest,q.items().last().offer().manifest)
    }
    @Test fun duplicateIntent() {
        val q = queue()
        q.add(outgoing())
        assertEquals(2,q.items().size)
    }
    @Test fun noExpiryRefresh() {
        val q = queue()
        refuse { q.add(incoming(501)) }
        q.prune(500) { grant }
        assertEquals(1,q.items().size)
        assertTrue(q.contains(outgoing()))
    }
    @Test fun noDirectionSwitch() {
        val q = queue()
        refuse { q.add(outgoing(2)) }
        q.remove(outgoing(2))
        assertTrue(q.contains(incoming()))
    }
    @Test fun revokedPermission() {
        val q = queue()
        q.prune(200) { if (it) grant else null }
        assertTrue(q.contains(outgoing()))
        assertFalse(q.contains(incoming()))
    }
    @Test fun replacementGrant() {
        val q = queue()
        q.prune(200) { MediaGrants.Grant(b(51),900) }
        assertTrue(q.items().isEmpty())
    }
    @Test fun expiredGrant() {
        val q = queue()
        q.prune(900) { grant }
        assertTrue(q.items().isEmpty())
    }
    @Test fun rollbackDenied() {
        val q = queue()
        q.prune(99) { grant }
        assertTrue(q.items().isEmpty())
    }
    @Test fun completedRemoved() {
        val q = queue()
        q.remove(incoming())
        assertFalse(MediaRecovery(q.encode()).contains(incoming()))
    }
    @Test fun capacity() {
        val q = MediaRecovery(null)
        for (i in 1..8) q.add(outgoing(i))
        refuse { q.add(outgoing(9)) }
        assertEquals(8,MediaRecovery(q.encode()).items().size)
    }
    @Test fun badEncoding() {
        val bytes = queue().encode()
        for (i in bytes.indices) refuse { MediaRecovery(bytes.copyOf(i)) }
        refuse { MediaRecovery(bytes + byteArrayOf(0)) }
        refuse { MediaRecovery(bytes.copyOf().also { it[0]++ }) }
        refuse { MediaRecovery(ByteArray(5000)) }
    }
    @Test fun isolatedSnapshots() {
        val q = queue()
        val saved = q.encode()
        val copy = MediaRecovery(saved)
        saved.fill(0)
        copy.items().last().offer().manifest.fill(0)
        copy.items().first().id.fill(0)
        assertArrayEquals(q.encode(),copy.encode())
    }
    @Test fun exclusiveAndCancellation() = runBlocking {
        val job = launch(start=CoroutineStart.UNDISPATCHED) {
            MediaRecovery.exclusive(b(5)) { awaitCancellation() }
        }
        try {
            try { MediaRecovery.exclusive(b(5)) { fail() }; fail() }
            catch (e: MediaHttps.Failed) { assertEquals(MediaHttps.Failure.BUSY,e.reason) }
            MediaRecovery.exclusive(b(6)) { assertTrue(job.isActive) }
        } finally { job.cancelAndJoin() }
        MediaRecovery.exclusive(b(5)) { assertTrue(job.isCompleted) }
    }
}
