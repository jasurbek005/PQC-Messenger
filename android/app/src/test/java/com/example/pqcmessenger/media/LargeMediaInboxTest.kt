package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test
import org.junit.Rule
import org.junit.rules.TemporaryFolder
import java.util.concurrent.CancellationException

class LargeMediaInboxTest {
    @get:Rule val tmp=TemporaryFolder()
    private val a=ByteArray(32){1}
    private val b=ByteArray(32){2}
    private val root=ByteArray(32){3}
    private val kind=LargeMediaKind.VIDEO
    private val data=ByteArray(262147){it.toByte()}
    private val size=data.size.toLong()
    private val hash=MediaCrypto.hash(data)
    private val chunks=mutableListOf<ByteArray>()
    private val id=LargeMediaCodec.stage(a,b,root,kind,size,data.inputStream(),object:LargeMediaCodec.Staging {
        override fun reserve(id:ByteArray) {}
        override fun put(index:Int,sealed:ByteArray) { chunks.add(sealed) }
        override fun commit() {}
        override fun abort() {}
    }) {}
    private val ctx=MediaContext(a,b,id)
    private fun inbox(scope:String="a")=LargeMediaInbox(tmp.root,scope.repeat(64))
    private fun files(ext:String)=tmp.root.resolve("pqcm-v2-in").listFiles()!!.filter { it.extension==ext }
    private fun read(fetch:(Int)->ByteArray)=inbox().receive(ctx,root,kind,size,hash,{},fetch)
    private fun interrupt() {
        try { read { if(it==1) throw CancellationException(); chunks[it] }; fail() }
        catch (_:CancellationException) {}
        assertTrue(files("ready").isEmpty())
        assertEquals(131088L,files("part").single().length())
    }
    @Test fun resumeAfterRestart() {
        interrupt()
        val asked=mutableListOf<Int>()
        assertEquals(2,read { asked.add(it); chunks[it] })
        assertEquals(listOf(1,2),asked)
        assertEquals(size+48,files("ready").single().length())
    }
    @Test fun noDuplicateDownloads() {
        assertEquals(3,read(chunks::get))
        assertEquals(0,read { error("unexpected fetch") })
    }
    @Test fun truncatedWriteRecovered() {
        interrupt()
        files("part").single().appendBytes(byteArrayOf(1,2))
        assertEquals(2,read(chunks::get))
    }
    @Test fun revokedBeforeStart() {
        try { inbox().receive(ctx,root,kind,size,hash,{ throw CancellationException() }) { error("fetch") }; fail() }
        catch (_:CancellationException) {}
        assertTrue(files("part").isEmpty())
    }
    @Test fun revokedDuringFetch() {
        var allowed=true
        try { inbox().receive(ctx,root,kind,size,hash,{if(!allowed) throw CancellationException()}) {
            allowed=false; chunks[it]
        }; fail() } catch (_:CancellationException) {}
        assertEquals(0L,files("part").single().length())
        assertTrue(files("ready").isEmpty())
    }
    @Test fun shortResponseNotStored() {
        try { read { byteArrayOf(1) }; fail() } catch (_:IllegalArgumentException) {}
        assertEquals(0L,files("part").single().length())
    }
    @Test fun checksumRequired() {
        try { inbox().receive(ctx,root,kind,size,ByteArray(32),{},chunks::get); fail() }
        catch (_:IllegalStateException) {}
        assertTrue(files("ready").isEmpty())
        assertEquals(1,read(chunks::get))
    }
    @Test fun separateScopes() {
        read(chunks::get)
        assertEquals(3,inbox("b").receive(ctx,root,kind,size,hash,{},chunks::get))
    }
    @Test fun cancelOnlyPartial() {
        interrupt()
        inbox().discardPartial(id)
        assertEquals(3,read(chunks::get))
        inbox().discardPartial(id)
        assertEquals(1,files("ready").size)
    }
    @Test fun capacity() {
        val n=104870400L
        val f=LargeMediaSpool.FLOOR+n
        val all=LargeMediaInbox.TOTAL_LIMIT-n
        val local=LargeMediaInbox.SCOPE_LIMIT-n
        assertTrue(LargeMediaInbox.fits(all,local,f,n))
        assertFalse(LargeMediaInbox.fits(all+1,local,f,n))
        assertFalse(LargeMediaInbox.fits(all,local+1,f,n))
        assertFalse(LargeMediaInbox.fits(all,local,f-1,n))
    }
}
