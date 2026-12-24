package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test
import java.io.InputStream
import java.security.MessageDigest
import java.util.concurrent.CancellationException

class LargeMediaCodecTest {
    private val a=ByteArray(32){1}
    private val b=ByteArray(32){2}
    private val root=ByteArray(32){3}
    private val video=LargeMediaKind.VIDEO
    private open class Sink:LargeMediaCodec.Staging {
        var committed=false
        var aborted=false
        var reserved=false
        val parts=mutableListOf<ByteArray>()
        override fun reserve(id:ByteArray) { check(!reserved); reserved=true }
        override fun put(index:Int,sealed:ByteArray) { check(reserved && index==parts.size); parts.add(sealed) }
        override fun commit() { committed=true }
        override fun abort() { aborted=true }
    }
    private fun stage(s:Sink,data:ByteArray,size:Long=data.size.toLong()) =
        LargeMediaCodec.stage(a,b,root,video,size,data.inputStream(),s){}
    @Test fun crossGroupAndTail() {
        val data=ByteArray(2097153){it.toByte()}
        val s=Sink()
        val id=stage(s,data)
        assertTrue(s.committed && !s.aborted)
        assertEquals(17,s.parts.size)
        assertArrayEquals(MediaCrypto.hash(data),LargeMediaCodec.verify(MediaContext(a,b,id),root,video,data.size.toLong(),{},s.parts::get))
    }
    @Test fun shortStreamAborts() {
        val s=Sink()
        try { stage(s,byteArrayOf(1),2); fail() } catch (_:IllegalArgumentException) {}
        assertTrue(s.aborted && !s.committed)
    }
    @Test fun cancelledStaging() {
        val s=object:Sink() {
            override fun put(index:Int,sealed:ByteArray) { throw CancellationException() }
        }
        try { stage(s,byteArrayOf(1)); fail() } catch (_:CancellationException) {}
        assertTrue(s.aborted && !s.committed)
    }
    @Test fun reservationFailureDoesNotAbortExistingData() {
        val s=Sink()
        s.reserved=true
        try { stage(s,byteArrayOf(1)); fail() } catch (_:IllegalStateException) {}
        assertFalse(s.aborted || s.committed)
        assertTrue(s.parts.isEmpty())
    }
    @Test fun freshIdentifiers() {
        assertFalse(stage(Sink(),a).contentEquals(stage(Sink(),a)))
    }
    @Test fun roundTrip100MiB() {
        val dir=java.nio.file.Files.createTempDirectory("pqcm-codec").toFile()
        try {
            val n=104857600L
            val input=object:InputStream() {
                var left=n
                override fun read()=if(left==0L) -1 else error("unexpected")
                override fun read(buf:ByteArray,off:Int,len:Int):Int {
                    val r=minOf(len,left.toInt())
                    buf.fill((left/131072).toByte(),off,off+r)
                    left-=r
                    return r
                }
            }
            val s=object:Sink() {
                override fun put(index:Int,sealed:ByteArray) { dir.resolve(index.toString()).writeBytes(sealed) }
            }
            val id=LargeMediaCodec.stage(a,b,root,video,n,input,s){}
            val expected=MessageDigest.getInstance("SHA-256")
            for(i in 800 downTo 1) expected.update(ByteArray(131072){i.toByte()})
            val got=LargeMediaCodec.verify(MediaContext(a,b,id),root,video,n,{}) { dir.resolve(it.toString()).readBytes() }
            assertArrayEquals(expected.digest(),got)
            assertTrue(s.committed)
        } finally { dir.deleteRecursively() }
    }
}
