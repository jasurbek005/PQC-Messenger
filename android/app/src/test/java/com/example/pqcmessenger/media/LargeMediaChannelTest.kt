package com.example.pqcmessenger.media

import okhttp3.*
import org.junit.Test
import org.junit.Assert.*

class LargeMediaChannelTest {
    private fun b(i:Int)=ByteArray(32){i.toByte()}
    private val alice=MediaGrants.Route(b(1),b(2),b(3)+b(11)+b(7),b(12)+b(6),true)
    private val bob=MediaGrants.Route(b(2),b(1),b(4)+b(12)+b(6),b(11)+b(7),false)
    private fun ledger(v2:Boolean=true)=MediaGrants(1000,null,v2).apply { optIn(true) }
    private val service="PQCN1|zufswxmeinjbexahmhri.supabase.co|13feed00"+"a".repeat(56)
    private val grant=MediaGrants.Grant(b(8),4000000000L)
    private val wire=LargeMediaWire(b(7),LargeMediaPlan(LargeMediaKind.IMAGE,1024))
    private fun channel(out:Boolean)=LargeMediaChannel(service,b(1),b(2),grant,out){grant}
    @Test fun separateGrants() {
        val a=ledger()
        val r=ledger()
        val q=a.start(alice)
        a.confirm(alice,q.id,r.answer(bob,q))
        val restored=MediaGrants(1001,a.encode(),true)
        assertArrayEquals(r.grant(false)!!.id,restored.grant(true)!!.id)
        restored.optIn(false)
        assertNull(MediaGrants(1002,restored.encode(),true).grant(true))
    }
    @Test(expected=IllegalArgumentException::class)
    fun cannotReuseLedger() { MediaGrants(1001,ledger(false).encode(),true) }
    @Test fun controlRoundTrip() {
        val result=LargeMediaChannel.control(MediaWire.Plan.discover(),b(1),b(2)) { bytes ->
            assertEquals(2,bytes[4].toInt())
            "PQMR".toByteArray()+byteArrayOf(2,2)+ByteArray(33)
        }
        assertNull((result as MediaWire.Discovery).item)
    }
    @Test(expected=IllegalArgumentException::class)
    fun noVersionFallback() {
        LargeMediaChannel.control(MediaWire.Plan.discover(),b(1),b(2)) {
            "PQMR".toByteArray()+byteArrayOf(1,2)+ByteArray(33)
        }
    }
    @Test(expected=IllegalStateException::class)
    fun direction() { channel(false).use { it.frame(wire.commit()) } }
    @Test(expected=IllegalStateException::class)
    fun foreignGrant() { channel(true).use { it.frame(wire.reserve(b(9),ByteArray(66))) } }
    @Test fun closeWipes() {
        val r=b(1);val w=b(2)
        val c=LargeMediaChannel(service,r,w,grant,true){grant}
        c.use { it.guard() }
        assertArrayEquals(b(0),r);assertArrayEquals(b(0),w)
        try { c.guard();fail() } catch (_:IllegalStateException) {}
    }
    @Test(expected=IllegalStateException::class)
    fun replacedGrant() {
        LargeMediaChannel(service,b(1),b(2),grant,true){ MediaGrants.Grant(b(5),grant.until) }.use { it.guard() }
    }
    private fun response(req:Request,code:Int)=Response.Builder().request(req)
        .protocol(Protocol.HTTP_1_1).code(code).message("test")
        .header("Cache-Control","no-store").header("Content-Type","application/octet-stream")
        .header("Retry-After","2").body(ResponseBody.create(null,if(code==200)b(5) else ByteArray(0))).build()
    @Test fun boundedBackoff() {
        val frame=channel(true).use { it.frame(wire.status()) }
        var count=0;var waits=0
        val reply=MediaHttps.largePost(service,frame,{}, { waits++ }) { req ->
            assertEquals("/functions/v1/pqc-media-v2/v2",req.url().encodedPath())
            response(req,if(count++==0)429 else 200)
        }
        assertEquals(2,waits);assertEquals(2,count)
        assertArrayEquals(b(5),reply)
        assertTrue(frame.all { it.toInt()==0 })
    }
    @Test fun revokedDuringBackoff() {
        val frame=channel(true).use { it.frame(wire.status()) }
        var enabled=true;var calls=0
        try {
            MediaHttps.largePost(service,frame,{check(enabled)},{enabled=false}) { calls++;response(it,429) }
            fail()
        } catch (_:IllegalStateException) {}
        assertEquals(1,calls)
        assertTrue(frame.all { it.toInt()==0 })
    }
    @Test fun noAmbiguousRetry() {
        var calls=0
        val frame=channel(true).use { it.frame(wire.status()) }
        try {
            MediaHttps.largePost(service,frame,{}) { calls++;response(it,503) }
            fail()
        } catch (e:MediaHttps.Failed) { assertEquals(503,e.status) }
        assertEquals(1,calls)
    }
}
