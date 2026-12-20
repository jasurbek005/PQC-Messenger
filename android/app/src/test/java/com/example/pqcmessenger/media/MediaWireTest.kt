package com.example.pqcmessenger.media

import com.example.pqcmessenger.media.MediaWire.Plan
import com.example.pqcmessenger.media.MediaWire.Op
import com.example.pqcmessenger.media.MediaWire.Ack
import com.example.pqcmessenger.media.MediaWire.Discovery
import com.example.pqcmessenger.media.MediaWire.Poll
import com.example.pqcmessenger.media.MediaWire.Chunk
import com.example.pqcmessenger.media.MediaWire.Status
import com.example.pqcmessenger.media.MediaWire.Inbox
import java.nio.ByteBuffer
import org.junit.Assert.*
import org.junit.Test

class MediaWireTest {
    private val id = ByteArray(32) { 7 }
    private val a = ByteArray(32) { 1 }
    private val b = ByteArray(32) { 2 }
    private val zero = ByteArray(32)
    private val status = Plan.status(Op.STATUS, id, 131073)
    private fun frame(op: Int, body: ByteArray = byteArrayOf(), key: ByteArray = id) =
        "PQMR".toByteArray() + byteArrayOf(1, op.toByte()) + key + body
    private fun state(s: Int, mask: Int = 0) =
        ByteBuffer.allocate(11).put(s.toByte()).putLong(99).putShort(mask.toShort()).array()
    private fun bad(block: () -> Unit) {
        try { block(); fail("Expected invalid frame") } catch (_: IllegalArgumentException) {}
    }

    @Test fun requestLayoutAndRetry() {
        val original = id.copyOf()
        val plan = Plan.challenge(id, 99, a)
        id.fill(0)
        val expected = "PQMT".toByteArray() + byteArrayOf(1,1) + a + b + original +
            ByteBuffer.allocate(8).putLong(99).array() + a
        plan.encode(a,b).fill(0)
        assertArrayEquals(expected, plan.encode(a,b))
        bad { plan.encode(ByteArray(96), b) }
        bad { plan.encode(a, ByteArray(64)) }
    }
    @Test fun acknowledgments() {
        for (plan in listOf(Plan.challenge(id,99,a), Plan.reply(id,b),
            Plan.complete(id,ByteArray(82)), Plan.reject(id))) {
            assertSame(Ack, plan.decode(frame(plan.op.code)))
            bad { plan.decode(frame(plan.op.code, byteArrayOf(1))) }
        }
    }
    @Test fun negotiation() {
        val plan = Plan.discover()
        assertArrayEquals(zero,plan.encode(a,b).copyOfRange(70,102))
        val body = byteArrayOf(1) + a + ByteBuffer.allocate(8).putLong(99).array() + b
        val item = (plan.decode(frame(2,body,zero)) as Discovery).item!!
        assertArrayEquals(b,item.tag)
        assertNull((Plan.poll(id).decode(frame(4,byteArrayOf(0))) as Poll).tag)
        assertArrayEquals(a,(Plan.poll(id).decode(frame(4,byteArrayOf(1)+a)) as Poll).tag)
        bad { plan.decode(frame(2,byteArrayOf(2),zero)) }
    }
    @Test fun reserveBounds() {
        val encoded = Plan.reserve(id,a,2097152,ByteArray(444)).encode(a,b)
        assertEquals(586,encoded.size)
        assertArrayEquals(byteArrayOf(0,32,0,0,0,16,1,-68),encoded.copyOfRange(134,142))
        bad { Plan.reserve(id,a,2097153,ByteArray(66)) }
        bad { Plan.reserve(id,a,1,ByteArray(65)) }
        bad { Plan.reserve(id,zero,1,ByteArray(66)) }
    }
    @Test fun chunkSizes() {
        assertEquals(131192,Plan.put(id,2097152,15,ByteArray(131088)).encode(a,b).size)
        val g = Plan.get(id,131073,1)
        val chunk = g.decode(frame(15,byteArrayOf(0,1)+ByteArray(17))) as Chunk
        assertEquals(17,chunk.sealedBytes.size)
        bad { g.decode(frame(15,byteArrayOf(0,0)+ByteArray(17))) }
        bad { g.decode(frame(15,byteArrayOf(0,1)+ByteArray(18))) }
        bad { Plan.put(id,131073,1,ByteArray(16)) }
        bad { Plan.get(id,1,1) }
    }
    @Test fun masks() {
        for (op in listOf(Op.STATUS,Op.COMMIT,Op.CANCEL)) {
            val p = Plan.status(op,id,2097152)
            assertEquals(65535,(p.decode(frame(op.code,state(3,65535))) as Status).mask)
        }
        for ((s,m) in listOf(1 to 1, 2 to 0, 2 to 4, 3 to 1, 5 to 1, 8 to 0))
            bad { status.decode(frame(13,state(s,m))) }
    }
    @Test fun proofLength() {
        assertEquals(82,(status.decode(frame(13,state(4)+ByteArray(82))) as Status).proof!!.size)
        bad { status.decode(frame(13,state(4))) }
        bad { status.decode(frame(13,state(6)+ByteArray(82))) }
    }
    @Test fun strictHeaderAndLength() {
        val ok = frame(13,state(3,3))
        for (n in 0 until ok.size) bad { status.decode(ok.copyOf(n)) }
        for (i in 0..37) bad { status.decode(ok.copyOf().also { it[i]++ }) }
        bad { status.decode(ok.copyOf(MediaWire.CAP+1)) }
        bad { status.decode(ok + byteArrayOf(0)) }
    }
    @Test fun inboxOrder() {
        fun item(key: ByteArray) = key + ByteBuffer.allocate(16).putLong(1).putInt(1)
            .putShort(1).putShort(66).array() + ByteArray(66)
        fun pair(x: ByteArray,y: ByteArray) =
            Plan.list().decode(frame(14,byteArrayOf(2)+item(x)+item(y),zero)) as Inbox
        assertEquals(2,pair(a,ByteArray(32){ -1 }).items.size)
        bad { pair(b,a) }
        bad { pair(a,a) }
        bad { pair(zero,a) }
    }
    @Test fun badRequests() {
        bad { Plan.poll(zero) }
        bad { Plan.reject(ByteArray(33)) }
        bad { Plan.complete(id,ByteArray(81)) }
        bad { Plan.reply(id,ByteArray(31)) }
        bad { Plan.status(Op.PUT,id,3) }
        bad { Plan.challenge(id,0,a) }
    }
}
