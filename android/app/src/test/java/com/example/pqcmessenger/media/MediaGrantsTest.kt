package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test

class MediaGrantsTest {
    private fun b(n: Int) = ByteArray(32) { n.toByte() }
    private val alice = MediaGrants.Route(b(1),b(2),b(3)+b(11)+b(7),b(12)+b(6),true)
    private val bob = MediaGrants.Route(b(2),b(1),b(4)+b(12)+b(6),b(11)+b(7),false)
    private fun ledger() = MediaGrants(1000,null).apply { optIn(true) }
    private val a = ledger()
    private val r = ledger()
    private val q = a.start(alice)
    private fun deny(f: () -> Unit) {
        try { f(); fail("Unexpected permission") }
        catch (_: IllegalArgumentException) {}
        catch (_: IllegalStateException) {}
    }
    @Test fun defaultDenied() {
        val g = MediaGrants(1000,null)
        deny { g.start(alice) }
        deny { g.answer(bob,q) }
        assertNull(g.grant(true))
    }
    @Test fun restartPending() {
        val g = MediaGrants(1100,a.encode())
        val c = g.start(alice)
        assertEquals(q.expiry,c.expiry)
        assertArrayEquals(q.tag,c.tag)
        assertArrayEquals(q.id,c.id)
        assertNull(g.grant(true))
    }
    @Test fun mutualGrant() {
        a.confirm(alice,q.id,r.answer(bob,q))
        val out = MediaGrants(1601,a.encode()).grant(true)!!
        val incoming = MediaGrants(1601,r.encode()).grant(false)!!
        assertArrayEquals(out.id,incoming.id)
        assertEquals(605800L,out.until)
        assertNull(a.grant(false))
        assertNull(r.grant(true))
    }
    @Test fun duplicateConfirmation() {
        val answer = r.answer(bob,q)
        a.confirm(alice,q.id,answer)
        deny { MediaGrants(1001,a.encode()).confirm(alice,q.id,answer) }
        deny { a.start(alice) }
    }
    @Test fun fixedReply() {
        val reply = r.answer(bob,q)
        val restored = MediaGrants(1100,r.encode())
        assertArrayEquals(reply,restored.answer(bob,q))
        deny { restored.answer(bob,ledger().start(alice)) }
        deny { restored.answer(bob,MediaWire.Challenge(q.id,q.expiry,b(0))) }
    }
    @Test fun expiredPending() {
        val g = MediaGrants(1600,a.encode())
        deny { g.confirm(alice,q.id,r.answer(bob,q)) }
        assertFalse(g.start(alice).id.contentEquals(q.id))
    }
    @Test fun expiresExactly() {
        a.confirm(alice,q.id,r.answer(bob,q))
        assertNotNull(MediaGrants(605799,a.encode()).grant(true))
        assertNull(MediaGrants(605800,a.encode()).grant(true))
        assertNull(MediaGrants(605800,r.encode()).grant(false))
    }
    @Test fun optOutAndReplay() {
        a.confirm(alice,q.id,r.answer(bob,q))
        a.optIn(false)
        r.optIn(false)
        assertNull(a.grant(true))
        val restored = MediaGrants(1001,r.encode())
        restored.optIn(true)
        assertNull(restored.grant(false))
        deny { restored.answer(bob,q) }
    }
    @Test fun forgedReply() {
        deny { a.confirm(alice,q.id,b(1)) }
        deny { a.confirm(alice,b(1),r.answer(bob,q)) }
        assertNull(a.grant(true))
    }
    @Test fun staleClockOrVersion() {
        deny { MediaGrants(999,a.encode()) }
        deny { MediaGrants(1000,a.encode().also { it[0]=2 }) }
        deny { MediaGrants(1000,a.encode()+byteArrayOf(1)) }
    }
    @Test fun wrongContact() {
        val other = MediaGrants.Route(b(9),b(1),b(4)+b(12)+b(6),b(11)+b(7),false)
        deny { r.answer(other,q) }
        assertNull(r.grant(false))
    }
    @Test fun immutableGrantId() {
        a.confirm(alice,q.id,r.answer(bob,q))
        a.grant(true)!!.id.fill(0)
        assertArrayEquals(q.id,a.grant(true)!!.id)
    }
}
