package com.example.pqcmessenger.media

import java.nio.ByteBuffer
import org.junit.Test
import org.junit.Assert.*

class LargeMediaWireTest {
    private val id=ByteArray(32){7}
    private val plan=LargeMediaPlan(LargeMediaKind.VIDEO,104857600)
    private val wire=LargeMediaWire(id,plan)
    private fun reply(state:Int=1)=ByteBuffer.allocate(189).putInt(0x50514d52).put(2).put(13)
        .put(id).put(state.toByte()).putLong(1234L).putInt(0x504d5302).put(id)
        .putInt(104857600).putShort(800).array()
    @Test fun reserveFields() {
        val b=ByteBuffer.wrap(wire.reserve(id,ByteArray(66)).encode(id,id))
        assertEquals(104857600,b.getInt(134))
        assertEquals(800,b.getShort(138).toInt())
    }
    @Test fun lastChunk() {
        val data=wire.put(799,ByteArray(131088)).encode(id,id)
        assertEquals(799,ByteBuffer.wrap(data).getShort(102).toInt())
    }
    @Test(expected=IllegalArgumentException::class) fun invalidIndex() { wire.get(800) }
    @Test(expected=IllegalArgumentException::class) fun invalidLength() { wire.put(799,ByteArray(17)) }
    @Test(expected=IllegalArgumentException::class) fun oldVersion() { wire.status().status(reply().apply { this[4]=1 }) }
    @Test(expected=IllegalArgumentException::class) fun incomplete() { wire.status().status(reply(3)) }
    @Test(expected=IllegalArgumentException::class) fun wrongId() { wire.status().status(reply().apply { this[6]=1 }) }
    @Test(expected=IllegalArgumentException::class) fun truncatedProof() { wire.status().status(reply(4)) }
    @Test fun emptyProgress() { assertEquals(800,wire.status().status(reply()).missing.size) }
}
