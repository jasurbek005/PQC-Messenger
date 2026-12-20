package com.example.pqcmessenger.media

import com.example.pqcmessenger.media.MediaWire.Op
import com.example.pqcmessenger.media.MediaUpload.Outcome
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.security.GeneralSecurityException

class MediaUploadTest {
    private fun b(n:Int) = ByteArray(32){n.toByte()}
    private val id = MediaContext.newTransferId()
    private val ctx = MediaContext(b(1),b(2),id)
    private val ticket = MediaUpload.Ticket(id,b(4),900)
    private val size = MediaLimits.CHUNK + 1
    private val saved = MediaSender(ctx,b(6)).use {
        val parts = listOf(it.sealChunk(ByteArray(size-1){42}),it.sealChunk(byteArrayOf(7)))
        MediaJournal.Snapshot(it.finish("image/png","sample.png").sealedManifest,parts)
    }
    private val ops = mutableListOf<Op>()
    private var allowed = true
    private var clock = 100L
    private fun status(s:Int,m:Int=0,d:Long=500,proof:ByteArray?=null) = MediaWire.Status(s,d,m,proof)
    private fun run(resume:Boolean=false, confirm:(ByteArray)->Unit={error("unexpected proof")},
                    send:(MediaWire.Plan)->MediaWire.Result):Outcome = runBlocking {
        MediaUpload.run(ticket,saved,size,resume,{allowed},{clock},{p,_ -> ops.add(p.op);send(p)},confirm)
    }
    private fun fails(f:()->Unit) {
        try { f(); fail("Unexpected success") }
        catch (_: IllegalStateException) {}
        catch (_: IllegalArgumentException) {}
        catch (_: GeneralSecurityException) {}
    }
    @Test fun frozenTicket() {
        val bytes = ticket.encode()
        val restored = MediaUpload.Ticket.read(bytes)
        bytes.fill(0)
        assertArrayEquals(id,restored.id)
        assertTrue(restored.matches(MediaGrants.Grant(b(4),900)))
        assertFalse(restored.matches(MediaGrants.Grant(b(4),901)))
        assertFalse(restored.matches(MediaGrants.Grant(b(5),900)))
        fails { MediaUpload.Ticket.read(bytes) }
    }
    @Test fun verifyAllChunks() {
        assertEquals(size,MediaUpload.verify(ctx,b(6),saved))
        saved.chunks[1][0]++
        fails { MediaUpload.verify(ctx,b(6),saved) }
    }
    @Test fun changedManifest() {
        saved.manifest[0]++
        fails { MediaUpload.verify(ctx,b(6),saved) }
    }
    @Test fun newUpload() {
        val results = listOf(status(1),status(2,1),status(2,3),status(3,3))
        assertEquals(Outcome.STORED,run { results[ops.lastIndex] })
        assertEquals(listOf(Op.RESERVE,Op.PUT,Op.PUT,Op.COMMIT),ops)
    }
    @Test fun resumeOnlyMissing() {
        val result = run(true) { p ->
            when(p.op) {
                Op.STATUS -> status(2,1)
                Op.PUT -> {
                    val bytes = p.encode(b(1),b(2))
                    assertEquals(1,bytes[103].toInt())
                    assertArrayEquals(saved.chunks[1],bytes.copyOfRange(104,bytes.size))
                    status(2,3)
                }
                Op.COMMIT -> status(3,3)
                else -> error("unexpected request")
            }
        }
        assertEquals(Outcome.STORED,result)
        assertEquals(listOf(Op.STATUS,Op.PUT,Op.COMMIT),ops)
    }
    @Test fun lostCommitResponse() {
        assertEquals(Outcome.STORED,run(true) { status(3,3) })
        assertEquals(listOf(Op.STATUS),ops)
    }
    @Test fun staleMask() {
        fails { run(true) { if(it.op == Op.STATUS) status(2,1) else status(2,2) } }
        assertEquals(2,ops.size)
    }
    @Test fun noProgress() {
        fails { run { status(1) } }
        assertEquals(2,ops.size)
    }
    @Test fun deadlineCannotMove() {
        fails { run { if(it.op == Op.RESERVE) status(1) else status(2,1,501) } }
    }
    @Test fun blockedDuringRequest() {
        fails { run { allowed=false; status(1) } }
        assertEquals(1,ops.size)
    }
    @Test fun expiredBeforeSend() {
        clock = 900
        fails { run { status(1) } }
        assertTrue(ops.isEmpty())
    }
    @Test fun terminalStates() {
        assertEquals(Outcome.REJECTED,run(true) { status(5) })
        assertEquals(Outcome.CANCELLED,run(true) { status(6) })
        assertEquals(Outcome.EXPIRED,run(true) { status(7) })
    }
    @Test fun authenticatedReceipt() {
        val proof = MediaReceiver(ctx,b(6),saved.manifest).use { r ->
            saved.chunks.forEachIndexed { i,c -> r.openChunk(i,c).fill(0) }
            r.finish().sealReceiptAfterDurableCommit(b(7))
        }
        val original = MediaReceiver(ctx,b(6),saved.manifest).use { MediaPrepared(it.manifest,saved.manifest) }
        val checkProof = { p:ByteArray -> MediaReceipt.verify(ctx,b(7),original,p) }
        assertEquals(Outcome.DELIVERED,run(true,checkProof) { status(4,proof=proof) })
        proof[0]++
        fails { run(true,checkProof) { status(4,proof=proof) } }
    }
    @Test fun missingProof() {
        fails { run(true,{fail()}) { status(4) } }
    }
}
