package com.example.pqcmessenger.media

import java.nio.ByteBuffer

/** Binary V2 data-plane only. Caller supplies authenticated metadata and enforces
 * grant, expiry and storage policy. No remote status alone proves delivery. */
internal class LargeMediaWire(transfer:ByteArray, private val plan:LargeMediaPlan) {
    private val id=transfer.copyOf()
    init { require(id.size==32 && id.any { it.toInt()!=0 }) }
    class Status(val state:Int,val deadline:Long,val missing:List<Int>,val unverifiedProof:ByteArray?)
    inner class Request internal constructor(private val op:Int,private val payload:ByteArray,private val index:Int=-1) {
        /** Transport must wipe the returned array after use. */
        fun encode(reader:ByteArray,writer:ByteArray):ByteArray {
            require(reader.size==32 && writer.size==32)
            return ByteBuffer.allocate(102+payload.size).putInt(0x50514d54).put(2).put(op.toByte())
                .put(reader).put(writer).put(id).put(payload).array()
        }
        private fun header(bytes:ByteArray):ByteBuffer {
            require(bytes.size in 38..143360)
            val b=ByteBuffer.wrap(bytes)
            require(b.int==0x50514d52 && b.get().toInt()==2 && b.get().toInt()==op)
            require(ByteArray(32).also { b.get(it) }.contentEquals(id))
            return b
        }
        fun chunk(bytes:ByteArray):ByteArray {
            require(op==15)
            val b=header(bytes)
            require(b.remaining()==2+plan.length(index)+MediaLimits.TAG && b.short.toInt()==index)
            return ByteArray(b.remaining()).also { b.get(it) }
        }
        fun status(bytes:ByteArray):Status {
            require(op in listOf(10,11,12,13,18))
            val b=header(bytes)
            require(b.remaining()>=9)
            val state=b.get().toInt()
            val deadline=b.long
            require(state in 1..7 && deadline in 1L..9007199254740991L)
            val n=42+plan.bitmapBytes
            require(b.remaining()==n+(if(state==4) 82 else 0))
            val missing=LargeMediaProgress.missing(plan,id,ByteArray(n).also { b.get(it) })
            require(when(state) {
                2 -> missing.size<plan.count
                3 -> missing.isEmpty()
                else -> missing.size==plan.count
            })
            val proof=if(state==4) ByteArray(82).also { b.get(it) } else null
            return Status(state,deadline,missing,proof)
        }
    }
    fun reserve(grant:ByteArray,manifest:ByteArray):Request {
        require(grant.size==32 && grant.any { it.toInt()!=0 } && manifest.size in 66..444)
        return Request(10,ByteBuffer.allocate(40+manifest.size).put(grant).putInt(plan.size.toInt())
            .putShort(plan.count.toShort()).putShort(manifest.size.toShort()).put(manifest).array())
    }
    fun put(index:Int,sealed:ByteArray):Request {
        require(sealed.size==plan.length(index)+MediaLimits.TAG)
        return Request(11,ByteBuffer.allocate(2+sealed.size).putShort(index.toShort()).put(sealed).array())
    }
    fun get(index:Int):Request {
        require(index in 0 until plan.count)
        return Request(15,ByteBuffer.allocate(2).putShort(index.toShort()).array(),index)
    }
    fun status()=Request(13,byteArrayOf())
    fun commit()=Request(12,byteArrayOf())
    fun cancel()=Request(18,byteArrayOf())
}
