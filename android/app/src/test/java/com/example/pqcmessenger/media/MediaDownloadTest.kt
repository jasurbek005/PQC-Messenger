package com.example.pqcmessenger.media

import com.example.pqcmessenger.media.MediaDownload.Decision
import com.example.pqcmessenger.media.MediaDownload.Outcome
import com.example.pqcmessenger.media.MediaWire.Op
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.security.GeneralSecurityException

/** Real envelope and receipt codecs, in-memory stand-in for the private journal. */
class MediaDownloadTest {
    private fun b(i: Int) = ByteArray(32) { i.toByte() }
    private val t = MediaContext.newTransferId()
    private val context = MediaContext(b(1),b(2),t)
    private val parts = mutableListOf<ByteArray>()
    private val original = MediaSender(context,b(6)).use {
        parts.add(it.sealChunk(ByteArray(MediaLimits.CHUNK){42}))
        parts.add(it.sealChunk(byteArrayOf(12)))
        it.finish("image/png","sample.png")
    }
    private val raw = MediaWire.Offer(t.copyOf(),500,original.manifest.size,original.sealedManifest)
    private val grant = MediaGrants.Grant(b(4),700)
    private var clock = 100L
    private var enabled = true
    private var next = 0
    private var starts = 0
    private var discarded = false
    private var sealed: ByteArray? = null
    private var generated = 0
    private var ambiguous = false
    private val ops = mutableListOf<Op>()
    private val receipts = mutableListOf<ByteArray>()
    private val sink = object : MediaDownload.Sink {
        override fun inspect(item: MediaWire.Offer) = MediaSupport.inspect(item,b(1),b(2),b(6),clock)
        override fun start(item: MediaWire.Offer): Int {
            starts++
            check(!ambiguous)
            return next
        }
        override fun append(id: ByteArray,index: Int,bytes: ByteArray) {
            assertArrayEquals(t,id)
            assertEquals(next,index)
            MediaReceiver(context,b(6),original.sealedManifest).use { r ->
                for (i in 0 until index) r.openChunk(i,parts[i]).fill(0)
                r.openChunk(index,bytes).fill(0)
            }
            next++
        }
        override fun complete(id: ByteArray): ByteArray {
            check(next == parts.size)
            if (sealed == null) {
                generated++
                sealed = MediaReceiver(context,b(6),original.sealedManifest).use { r ->
                    parts.forEachIndexed { i,c -> r.openChunk(i,c).fill(0) }
                    r.finish().sealReceiptAfterDurableCommit(b(7))
                }
            }
            return sealed!!.copyOf()
        }
        override fun canReject(item: MediaWire.Offer) = sealed == null
        override fun rejected(item: MediaWire.Offer) { discarded = true }
    }
    private fun inspect() = MediaDownload.Invitation.inspect(raw,grant,clock,sink::inspect)
    private val invite = inspect()
    private fun decide(decision: Decision, permission: MediaGrants.Grant = grant,
                       alter: (MediaWire.Result) -> MediaWire.Result = { it }) = runBlocking {
        MediaDownload.decide(invite,decision,permission,sink,{clock},{enabled}) { p,limit ->
            assertEquals(500L,limit)
            assertArrayEquals(t,p.operationId())
            ops.add(p.op)
            val body = p.encode(b(2),b(3)).drop(102).toByteArray()
            alter(when(p.op) {
                Op.GET -> {
                    assertArrayEquals(byteArrayOf(0,next.toByte()),body)
                    MediaWire.Chunk(next,parts[next].copyOf())
                }
                Op.COMPLETE -> {
                    MediaReceipt.verify(context,b(7),original,body)
                    receipts.add(body)
                    MediaWire.Ack
                }
                Op.REJECT -> MediaWire.Ack
                else -> throw AssertionError("Unexpected operation")
            })
        }
    }
    private fun fails(f: () -> Unit) {
        try { f(); fail("Expected failure") }
        catch (_: IllegalStateException) {}
        catch (_: IllegalArgumentException) {}
        catch (_: GeneralSecurityException) {}
    }

    @Test fun metadataOnly() {
        assertEquals("sample.png",invite.metadata.filename)
        assertEquals("image/png",invite.metadata.mime)
        assertEquals(0,starts)
        assertTrue(ops.isEmpty())
    }
    @Test fun frozenOffer() {
        raw.id.fill(0)
        raw.manifest.fill(0)
        invite.id.fill(0)
        assertArrayEquals(t,invite.id)
        assertArrayEquals(original.sealedManifest,invite.snapshot().manifest)
    }
    @Test fun invalidManifest() {
        raw.manifest[1]++
        fails { inspect() }
        assertEquals(0,starts)
    }
    @Test fun rejectWithoutFetch() {
        assertEquals(Outcome.REJECTION_ACKNOWLEDGED,decide(Decision.REJECT))
        assertEquals(listOf(Op.REJECT),ops)
        assertEquals(0,starts)
        assertTrue(discarded)
    }
    @Test fun rejectNeedsAck() {
        fails { decide(Decision.REJECT) { MediaWire.Poll(null) } }
        assertFalse(discarded)
    }
    @Test fun fullReceive() {
        assertEquals(Outcome.RECEIPT_ACKNOWLEDGED,decide(Decision.ACCEPT))
        assertEquals(listOf(Op.GET,Op.GET,Op.COMPLETE),ops)
        assertEquals(1,receipts.size)
    }
    @Test fun resumePartial() {
        next = 1
        decide(Decision.ACCEPT)
        assertEquals(listOf(Op.GET,Op.COMPLETE),ops)
    }
    @Test fun changedGrant() {
        fails { decide(Decision.ACCEPT,MediaGrants.Grant(b(5),700)) }
        assertTrue(ops.isEmpty())
    }
    @Test fun expiredOffer() {
        clock = 500
        fails { decide(Decision.ACCEPT) }
        assertEquals(0,starts)
    }
    @Test fun revokedWhileFetching() {
        fails { decide(Decision.ACCEPT) { enabled=false; it } }
        assertEquals(0,next)
        assertEquals(0,generated)
    }
    @Test fun wrongIndex() {
        fails { decide(Decision.ACCEPT) { MediaWire.Chunk(1,parts[0]) } }
        assertEquals(0,next)
    }
    @Test fun truncatedChunk() {
        fails { decide(Decision.ACCEPT) { MediaWire.Chunk(0,ByteArray(17)) } }
        assertEquals(0,next)
    }
    @Test fun tamperingStopsReceipt() {
        fails { decide(Decision.ACCEPT) { (it as MediaWire.Chunk).sealedBytes[0]++; it } }
        assertEquals(0,generated)
        assertEquals(0,next)
    }
    @Test fun lostAckReusesProof() {
        fails { decide(Decision.ACCEPT) { if (ops.last()==Op.COMPLETE) error("lost ack"); it } }
        decide(Decision.ACCEPT)
        assertEquals(1,generated)
        assertArrayEquals(receipts[0],receipts[1])
        assertEquals(listOf(Op.GET,Op.GET,Op.COMPLETE,Op.COMPLETE),ops)
    }
    @Test fun noRejectAfterProof() {
        decide(Decision.ACCEPT)
        fails { decide(Decision.REJECT) }
        assertFalse(Op.REJECT in ops)
    }
    @Test fun ambiguousProofStops() {
        ambiguous = true
        fails { decide(Decision.ACCEPT) }
        assertTrue(ops.isEmpty())
    }
}
