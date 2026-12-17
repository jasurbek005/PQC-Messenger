package com.example.pqcmessenger.crypto

import org.junit.Test
import java.security.GeneralSecurityException
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.CountDownLatch
import kotlinx.coroutines.runBlocking

class XWingExchangeTest {
    private val identity = HybridIdentity()
    private val a = identity.generateKeyPair()
    private val b = identity.generateKeyPair()

    private fun offer() = XWingExchange.start(a, b.publicKey)
    private fun reply(first: ByteArray) = XWingExchange.respond(b, a.publicKey, first) { true }
    private fun changed(frame: ByteArray, at: Int) = frame.clone().also {
        it[at] = (it[at].toInt() xor 1).toByte()
    }

    private inline fun <reified E : Exception> rejects(action: () -> Unit) {
        try { action() } catch (e: Exception) {
            if (e is E) return
            throw e
        }
        throw AssertionError("Unexpected acceptance")
    }

    private class Store : PqcmSession.Store {
        var next = 0L
        var last = -1L
        private var session: String? = null
        override suspend fun installNew(id: String, role: PqcmV1.Role,
                                        send: ByteArray, receive: ByteArray) {
            check(session == null && !send.contentEquals(receive))
            session = id
        }
        override suspend fun advance(id: String, outgoing: Boolean, expected: Long, next: Long) {
            check(id == session && expected == if (outgoing) this.next else last)
            if (outgoing) this.next = next else last = next
        }
    }

    @Test fun signedExchangeAndTraffic() = runBlocking {
        val i = offer()
        val m1 = i.m1
        val r = XWingExchange.respond(b, a.publicKey, m1) { it.fill(0); true }
        val m2 = r.m2
        val wait = i.accept(m2)
        val m3 = wait.m3
        val staged = r.accept(m3)
        val m4 = staged.m4
        check(listOf(m1.size,m2.size,m3.size,m4.size) == listOf(8601,4601,76,76))
        val left = wait.accept(m4)
        val right = staged.keys
        check(left.sid.contentEquals(right.sid))
        check(left.i2r.contentEquals(right.i2r) && left.r2i.contentEquals(right.r2i))
        val x = PqcmSession.install(Store(), PqcmV1.Role.INITIATOR, left.sid, left)
        val y = PqcmSession.install(Store(), PqcmV1.Role.RESPONDER, right.sid, right)
        left.close()
        staged.close()
        try {
            val body = "Salom 🔐".toByteArray()
            val msg = x.send(body)
            check(y.receive(msg).contentEquals(body))
            rejects<GeneralSecurityException> { y.receive(msg) }
            check(x.receive(y.send(body)).contentEquals(body))
            rejects<IllegalStateException> { i.accept(m2) }
            rejects<IllegalStateException> { r.accept(m3) }
            rejects<IllegalStateException> { wait.accept(m4) }
        } finally { x.close(); y.close() }
    }

    @Test fun authenticateBeforeReservation() {
        val i = offer()
        val first = i.m1
        var requests = 0
        fun submit(m: ByteArray) = XWingExchange.respond(b, a.publicKey, m) {
            requests++
            false
        }
        for (at in listOf(0, 12, 44, 2028, 4012, 5228, 8600)) {
            rejects<IllegalArgumentException> { submit(changed(first,at)) }
        }
        rejects<IllegalArgumentException> { submit(first.copyOf(8600)) }
        val stranger = identity.generateKeyPair()
        rejects<IllegalArgumentException> {
            XWingExchange.respond(b, stranger.publicKey, first) { requests++; true }
        }
        check(requests == 0)
        rejects<IllegalStateException> { submit(first) }
        check(requests == 1)
        i.close()
        rejects<IllegalStateException> { i.accept(ByteArray(4601)) }
    }

    @Test fun damagedM2ConsumesPrivateHandle() {
        for (at in listOf(12, 76, 1196, 4568, 4600)) {
            val i = offer()
            val r = reply(i.m1)
            val m = r.m2
            if (at == 4600) rejects<GeneralSecurityException> { i.accept(changed(m,at)) }
            else rejects<IllegalArgumentException> { i.accept(changed(m,at)) }
            rejects<IllegalStateException> { i.accept(m) }
            r.close()
        }
    }

    @Test fun damagedConfirmationsCannotBeRetried() {
        val i = offer()
        val r = reply(i.m1)
        val w = i.accept(r.m2)
        rejects<GeneralSecurityException> { r.accept(changed(w.m3,75)) }
        rejects<IllegalStateException> { r.accept(w.m3) }
        w.close()
        val i2 = offer()
        val r2 = reply(i2.m1)
        val w2 = i2.accept(r2.m2)
        val staged = r2.accept(w2.m3)
        rejects<GeneralSecurityException> { w2.accept(changed(staged.m4,75)) }
        rejects<IllegalStateException> { w2.accept(staged.m4) }
        staged.close()
    }

    @Test fun concurrentDecapsulationIsSingleUse() {
        val i = offer()
        val r = reply(i.m1)
        val gate = CountDownLatch(1)
        val pool = Executors.newFixedThreadPool(2)
        try {
            val jobs = List(2) {
                pool.submit(Callable {
                    gate.await()
                    try { i.accept(r.m2).close(); 1 } catch (_: IllegalStateException) { 0 }
                })
            }
            gate.countDown()
            check(jobs.sumOf { it.get() } == 1)
        } finally { pool.shutdownNow(); r.close() }
    }
}
