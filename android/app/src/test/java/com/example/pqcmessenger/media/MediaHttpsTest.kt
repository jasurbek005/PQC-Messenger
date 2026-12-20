package com.example.pqcmessenger.media

import com.example.pqcmessenger.media.MediaHttps.Failed
import com.example.pqcmessenger.media.MediaHttps.Failure
import kotlinx.coroutines.*
import okhttp3.*
import okio.Buffer
import org.junit.Assert.*
import org.junit.Test

class MediaHttpsTest {
    private val host = "zufswxmeinjbexahmhri.supabase.co"
    private val token = "13feed00" + "a".repeat(56)
    private val service = "PQCN1|$host|$token"
    private val id = ByteArray(32) { 1 }
    private val plan = MediaWire.Plan.reject(id)
    private val reply = "PQMR".toByteArray() + byteArrayOf(1,17) + id
    private val req = MediaHttps.request(service, plan.encode(id,id))

    private fun response(bytes: ByteArray = reply, code: Int = 200) = Response.Builder()
        .request(req).protocol(Protocol.HTTP_1_1).message("test").code(code)
        .header("Cache-Control","no-store").header("Content-Type","application/octet-stream")
        .body(ResponseBody.create(null,-1L,Buffer().write(bytes)))

    private fun failAs(reason: Failure = Failure.INVALID, action: () -> Unit) {
        try { action(); fail("Expected failure") }
        catch (e: Failed) { assertEquals(reason,e.reason); assertFalse(e.toString().contains(token)) }
    }

    private fun bytes(r: Request) = Buffer().also { r.body()!!.writeTo(it) }.readByteArray()
    private fun execute(expiry: Long = 500, guard: () -> Boolean = {true},
        pause: (Long) -> Unit = {}, send: (Request) -> MediaWire.Result) = runBlocking {
        MediaHttps.run(plan, service, id, id, expiry, guard, {100L}, {pause(it)}, {_,r -> send(r)})
    }

    @Test fun endpoint() {
        assertEquals("POST",req.method())
        assertEquals("https://$host/functions/v1/pqc-media/v1",req.url().toString())
        assertEquals(listOf("Bearer $token"),req.headers("Authorization"))
        assertEquals("identity",req.header("Accept-Encoding"))
        assertEquals("no-store",req.header("Cache-Control"))
        assertNull(req.header("Cookie"))
        assertArrayEquals(plan.encode(id,id),bytes(req))
    }
    @Test fun rejectForeignService() {
        for (s in listOf(service.replace(host,"evil.example"),service+"\n",service.uppercase(),token))
            failAs { MediaHttps.request(s,ByteArray(102)) }
    }
    @Test fun exactResponse() {
        assertSame(MediaWire.Ack,MediaHttps.parse(plan,response().build()))
        failAs { MediaHttps.parse(plan,response(reply+byteArrayOf(0)).build()) }
    }
    @Test fun redirectsAndEncoding() {
        failAs { MediaHttps.parse(plan,response(code=307).build()) }
        failAs { MediaHttps.parse(plan,response().header("Content-Encoding","gzip").build()) }
        failAs { MediaHttps.parse(plan,response().removeHeader("Cache-Control").build()) }
        failAs { MediaHttps.parse(plan,response().addHeader("Content-Type","text/plain").build()) }
    }
    @Test fun declaredLengths() {
        for (s in listOf("143361","-1","03","39","38,38"))
            failAs { MediaHttps.parse(plan,response().header("Content-Length",s).build()) }
        failAs { MediaHttps.parse(plan,response().header("Content-Length","38")
            .header("Transfer-Encoding","chunked").build()) }
    }
    @Test fun streamedOverflow() {
        failAs { MediaHttps.parse(plan,response(ByteArray(MediaWire.CAP+1)).build()) }
    }
    @Test fun errorBody() {
        failAs { MediaHttps.parse(plan,response(code=401).build()) }
        failAs(Failure.HTTP) { MediaHttps.parse(plan,response(byteArrayOf(),401).build()) }
    }
    @Test fun rateAndWipe() {
        var seen: Request? = null
        var count = 0
        val waits = mutableListOf<Long>()
        execute(pause={ waits.add(it) }) {
            if (count++ == 0) {
                seen = it
                MediaHttps.parse(plan,response(byteArrayOf(),429).header("Retry-After","60").build())
            } else {
                assertSame(seen,it)
                assertArrayEquals(plan.encode(id,id),bytes(it))
                MediaWire.Ack
            }
        }
        assertEquals(listOf(60L),waits)
        assertTrue(bytes(seen!!).all { it.toInt() == 0 })
    }
    @Test fun retryLimit() {
        var count = 0
        failAs(Failure.NETWORK) { execute { count++; throw Failed(Failure.NETWORK) } }
        assertEquals(6,count)
    }
    @Test fun conflictAndExpiry() {
        failAs(Failure.HTTP) { execute(pause={ fail() }) { throw Failed(Failure.HTTP,409) } }
        failAs(Failure.EXPIRED) { execute(120,pause={ fail() }) { throw Failed(Failure.HTTP,503,30) } }
        failAs(Failure.HTTP) { execute(pause={ fail() }) { throw Failed(Failure.HTTP,429,90) } }
    }
    @Test fun revokedDuringRequest() {
        var allowed = true
        failAs(Failure.DENIED) { execute(guard={allowed}) { allowed=false; MediaWire.Ack } }
    }
    @Test fun activeLimitsAndRelease() = runBlocking {
        suspend fun attempt(p: MediaWire.Plan, block: suspend () -> Unit) {
            MediaHttps.run(p,service,id,id,200,{true},{100},{},{_,_ -> block(); MediaWire.Ack})
        }
        val one = launch(start=CoroutineStart.UNDISPATCHED) { attempt(plan) { awaitCancellation() } }
        val two = launch(start=CoroutineStart.UNDISPATCHED) { attempt(MediaWire.Plan.list()) { awaitCancellation() } }
        try {
            try { attempt(MediaWire.Plan.reject(ByteArray(32){3})) { fail() }; fail() }
            catch (e: Failed) { assertEquals(Failure.BUSY,e.reason) }
            two.cancelAndJoin()
            try { attempt(MediaWire.Plan.poll(id)) { fail() }; fail() }
            catch (e: Failed) { assertEquals(Failure.BUSY,e.reason) }
        } finally { one.cancelAndJoin(); two.cancelAndJoin() }
        attempt(plan) {}
    }
}
