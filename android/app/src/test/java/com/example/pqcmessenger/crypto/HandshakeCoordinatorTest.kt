package com.example.pqcmessenger.crypto

import java.util.UUID
import java.security.GeneralSecurityException
import javax.crypto.KeyGenerator
import kotlinx.coroutines.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class HandshakeCoordinatorTest {
    @get:Rule val root = TemporaryFolder()

    private class Store : PqcmSession.Store {
        var installs = 0
        var beforeReturn: suspend () -> Unit = {}
        var afterAdvance: () -> Unit = {}
        val claims = mutableSetOf<String>()
        var next = 0L
        var last = -1L
        override suspend fun installNew(id: String, role: PqcmV1.Role, send: ByteArray, receive: ByteArray) {
            check(installs++ == 0)
            beforeReturn()
        }
        override suspend fun advance(id: String, outgoing: Boolean, expected: Long, next: Long) {
            check(expected == if (outgoing) this.next else last)
            if (outgoing) this.next = next else last = next
            afterAdvance()
        }
    }

    private fun vault(): IdentityVault {
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        return IdentityVault(root.newFolder()) { key }
    }

    private inner class Pairing {
        val a = vault()
        val b = vault()
        val alice = a.provision()
        val bob = b.provision()
        val ap = a.enroll(UUID.randomUUID(), bob, IdentityVault.fingerprint(bob))
        val bp = b.enroll(UUID.randomUUID(), alice, IdentityVault.fingerprint(alice))
        val left = Store()
        val right = Store()
        var time = 400L
        fun responder() = HandshakeCoordinator(b, bp, right, right.claims::add) { time }
        val i = HandshakeCoordinator(a, ap, left, left.claims::add) { time }
        val r = responder()
        suspend fun toM3() = i.receiveM2(r.receiveM1(i.start()))
        suspend fun connect() = i.receiveM4(r.receiveM3(toM3()))
    }

    private suspend inline fun <reified E : Exception> reject(crossinline action: suspend () -> Unit) {
        try { action() } catch (e: Exception) {
            if (e is E) return
            throw e
        }
        throw AssertionError("Unexpected acceptance")
    }

    @Test fun bidirectionalAndOrdered() = runBlocking {
        val p = Pairing()
        reject<IllegalStateException> { p.i.receiveM4(ByteArray(76)) }
        val m3 = p.toM3()
        check(p.right.installs == 0 && p.left.installs == 0)
        val m4 = p.r.receiveM3(m3)
        check(p.right.installs == 1 && p.left.installs == 0)
        p.i.receiveM4(m4)
        check(p.left.installs == 1)
        reject<IllegalStateException> { p.r.receiveM3(m3) }
        reject<IllegalStateException> { p.i.receiveM4(m4) }
        p.time += 100_000
        val text = "Salom!".toByteArray()
        val packet = p.i.send(text)
        check(p.r.receive(packet).contentEquals(text))
        check(p.i.receive(p.r.send(text)).contentEquals(text))
        reject<GeneralSecurityException> { p.r.receive(packet) }
        check(p.r.state == HandshakeCoordinator.State.CLOSED)
        p.i.close()
    }

    @Test fun rejectReplayAcrossCoordinators() = runBlocking {
        val p = Pairing()
        val m1 = p.i.start()
        val bad = m1.clone().also { it[76] = (it[76].toInt() xor 1).toByte() }
        reject<IllegalArgumentException> { p.responder().receiveM1(bad) }
        check(p.right.claims.isEmpty())
        p.r.receiveM1(m1)
        p.r.close()
        reject<IllegalStateException> { p.responder().receiveM1(m1) }
        check(p.right.claims.size == 1 && p.right.claims != p.left.claims)
        p.i.close()
    }

    @Test fun failedInstallNeverPublishesAck() = runBlocking {
        val p = Pairing()
        val m3 = p.toM3()
        p.right.beforeReturn = { error("uncertain write") }
        reject<IllegalStateException> { p.r.receiveM3(m3) }
        reject<IllegalStateException> { p.r.receiveM3(m3) }
        check(p.right.installs == 1 && p.left.installs == 0)
        p.i.close()
    }

    @Test fun revokedDuringInstall() = runBlocking {
        val p = Pairing()
        val m3 = p.toM3()
        p.right.beforeReturn = { p.b.revoke(p.bp) }
        reject<IllegalStateException> { p.r.receiveM3(m3) }
        check(p.r.state == HandshakeCoordinator.State.CLOSED)
        p.i.close()
    }

    @Test fun expiryAndClockRegression() = runBlocking {
        val p = Pairing()
        val m3 = p.toM3()
        p.right.beforeReturn = { p.time += 60_000 }
        reject<IllegalStateException> { p.r.receiveM3(m3) }
        p.i.close()
        val q = Pairing()
        val m2 = q.r.receiveM1(q.i.start())
        q.time--
        reject<IllegalStateException> { q.i.receiveM2(m2) }
        q.r.close()
    }

    @Test fun cancelDuringSuspension() = runBlocking {
        val p = Pairing()
        val m3 = p.toM3()
        val entered = CompletableDeferred<Unit>()
        val resume = CompletableDeferred<Unit>()
        p.right.beforeReturn = { entered.complete(Unit); resume.await() }
        val job = async { reject<IllegalStateException> { p.r.receiveM3(m3) } }
        entered.await()
        reject<IllegalStateException> { p.r.receiveM3(m3) }
        p.r.close()
        resume.complete(Unit)
        job.await()
        check(p.r.state == HandshakeCoordinator.State.CLOSED && p.right.installs == 1)
        p.i.close()
    }

    @Test fun revokedDuringReceiveDiscardsPlaintext() = runBlocking {
        val p = Pairing()
        p.connect()
        val packet = p.i.send(byteArrayOf(42))
        p.right.afterAdvance = { p.b.revoke(p.bp) }
        reject<IllegalStateException> { p.r.receive(packet) }
        check(p.right.last == 0L && p.r.state == HandshakeCoordinator.State.CLOSED)
        p.i.close()
    }

    @Test fun changedTrustStopsActiveSender() = runBlocking {
        val p = Pairing()
        p.connect()
        val revoked = p.a.revoke(p.ap)
        p.a.retrust(revoked, revoked.peer)
        reject<IllegalStateException> { p.i.send(byteArrayOf(7)) }
        check(p.left.next == 0L && p.i.state == HandshakeCoordinator.State.CLOSED)
        p.r.close()
    }

    @Test fun badM4DoesNotInstallInitiator() = runBlocking {
        val p = Pairing()
        val ack = p.r.receiveM3(p.toM3())
        ack[75] = (ack[75].toInt() xor 1).toByte()
        reject<GeneralSecurityException> { p.i.receiveM4(ack) }
        check(p.left.installs == 0)
        p.r.close()
    }
}
