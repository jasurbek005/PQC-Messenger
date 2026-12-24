package com.example.pqcmessenger.media

import java.io.IOException
import java.nio.ByteBuffer
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class LargeMediaTransferTest {
    @get:Rule val tmp=TemporaryFolder()
    private val a=ByteArray(32){1}
    private val b=ByteArray(32){2}
    private val key=ByteArray(32){3}
    private val kind=LargeMediaKind.VIDEO
    private val data=ByteArray(262147){it.toByte()}
    private val digest=MediaCrypto.hash(data)
    private val size=data.size.toLong()
    private val spool by lazy { LargeMediaSpool(tmp.root,"a".repeat(64)) }
    private val id by lazy { spool.stage(a,b,key,kind,size,data.inputStream()){} }
    private val inbox by lazy { LargeMediaInbox(tmp.root,"a".repeat(64)) }
    private val reservation=LargeMediaTransfer.Reservation(a,ByteArray(66))
    private val parts=mutableMapOf<Int,ByteArray>()
    private val ops=mutableListOf<Int>()
    private var state=1
    private var interruptPut=false
    private var interruptGet=false
    private var expired=false
    private var allowed=true
    private var revoke=false
    private var omit=false
    private var calls=0
    private val sent=mutableListOf<Int>()
    private val received=mutableListOf<Int>()
    private val progress=mutableListOf<Int>()
    private fun serve(req:LargeMediaWire.Request):ByteArray {
        val frame=req.encode(a,b)
        val op=frame[5].toInt()
        ops.add(op)
        val head=ByteBuffer.allocate(38).putInt(0x50514d52).put(2).put(op.toByte()).put(id).array()
        if(revoke) allowed=false
        if(op==11 || op==15) {
            val i=ByteBuffer.wrap(frame).getShort(102).toInt()
            if(op==15) {
                if(interruptGet && i==1) throw IOException()
                received.add(i)
                return head+frame.copyOfRange(102,104)+parts.getValue(i)
            }
            sent.add(i)
            if(!omit) { parts[i]=frame.copyOfRange(104,frame.size); state=2 }
            if(interruptPut && i==1) throw IOException()
        }
        if(op==12) { check(parts.size==3); state=3 }
        val mask=parts.keys.fold(0){ x,i->x or (1 shl i) }
        return ByteBuffer.allocate(90).put(head).put(state.toByte()).putLong(900)
            .putInt(0x504d5302).put(id).putInt(size.toInt()).putShort(3).put(mask.toByte()).array()
    }
    private fun transfer()=LargeMediaTransfer(MediaContext(a,b,id),kind,size,1000,
        {if(expired) 1000L else 100L},{calls++;check(allowed)},::serve)
    private fun upload(resume:Boolean=false)=transfer().upload(spool,a,b,key,digest,
        if(resume) null else reservation){n,total->assertEquals(3,total);progress.add(n)}
    private fun download()=transfer().download(inbox,key,digest)
    @Test fun roundTrip() {
        assertEquals(3,upload().state)
        assertEquals(listOf(0,1,2,3),progress)
        assertEquals(3,download())
        assertEquals(0,download())
        assertEquals(listOf(0,1,2),received)
    }
    @Test fun droppedPutReply() {
        interruptPut=true
        try { upload(); fail() } catch (_:IOException) {}
        interruptPut=false
        assertEquals(3,upload(true).state)
        assertEquals(listOf(0,1,2),sent)
        assertEquals(listOf(10,11,11,13,11,12),ops)
    }
    @Test fun resumeDownload() {
        upload()
        interruptGet=true
        try { download();fail() } catch (_:IOException) {}
        interruptGet=false
        assertEquals(2,download())
        assertEquals(listOf(0,1,2),received)
    }
    @Test fun expiredNoNetwork() {
        expired=true
        try { upload();fail() } catch (_:IllegalStateException) {}
        assertTrue(ops.isEmpty())
    }
    @Test fun revocationAfterReserve() {
        revoke=true
        try { upload();fail() } catch (_:IllegalStateException) {}
        assertEquals(listOf(10),ops)
    }
    @Test fun withheldAckStopsCommit() {
        omit=true
        try { upload();fail() } catch (_:IllegalStateException) {}
        assertEquals(listOf(10,11),ops)
    }
    @Test fun mismatchedDigestStopsBeforeReserve() {
        try { transfer().upload(spool,a,b,key,ByteArray(32),reservation){_,_->};fail() }
        catch (_:IllegalStateException) {}
        assertTrue(ops.isEmpty())
    }
    @Test fun committedResumeIsStatusOnly() {
        upload()
        ops.clear()
        assertEquals(3,upload(true).state)
        assertEquals(listOf(13),ops)
    }
    @Test fun revokedDownloadStopsBeforeGet() {
        upload()
        allowed=false
        try { download();fail() } catch (_:IllegalStateException) {}
        assertTrue(received.isEmpty())
    }
    @Test fun terminalReplyKeepsLocalSpool() {
        state=6
        assertEquals(6,upload(true).state)
        assertTrue(sent.isEmpty())
        assertArrayEquals(digest,spool.verify(a,b,key,kind,size,id){})
    }
}
