package com.example.pqcmessenger.media

import java.io.Closeable

/** Scoped V2 transport. Owns fresh credential arrays. Do not retain outside use(). */
internal class LargeMediaChannel(private val server:String,private val reader:ByteArray,
    private val writer:ByteArray,grant:MediaGrants.Grant,private val outgoing:Boolean,
    private val current:()->MediaGrants.Grant?):Closeable {
    private val id=grant.id.copyOf()
    val until=grant.until
    private var closed=false

    fun guard() {
        check(!closed)
        val fresh=checkNotNull(current())
        check(fresh.until==until && fresh.id.contentEquals(id) && System.currentTimeMillis()/1000<until)
    }

    fun reservation(metadata:ByteArray):LargeMediaTransfer.Reservation {
        guard()
        check(outgoing)
        return LargeMediaTransfer.Reservation(id,metadata)
    }

    internal fun frame(request:LargeMediaWire.Request):ByteArray {
        guard()
        val bytes=request.encode(reader,writer)
        try {
            val op=bytes[5].toInt()
            check(if(outgoing) op in listOf(10,11,12,13,18) else op==15)
            if(op==10) check(bytes.copyOfRange(102,134).contentEquals(id))
            return bytes
        } catch(e:Throwable) { bytes.fill(0);throw e }
    }

    fun exchange(request:LargeMediaWire.Request):ByteArray =
        MediaHttps.largePost(server,frame(request),::guard)

    override fun close() {
        closed=true
        reader.fill(0);writer.fill(0);id.fill(0)
    }

    companion object {
        // The four control operations share their field layout with V1 only.
        fun control(plan:MediaWire.Plan,reader:ByteArray,writer:ByteArray,
                    send:(ByteArray)->ByteArray):MediaWire.Result {
            require(plan.op.code in 1..4)
            val bytes=plan.encode(reader,writer)
            try {
                bytes[4]=2
                val reply=send(bytes)
                try {
                    require(reply.size in 38..MediaWire.CAP && reply[4].toInt()==2)
                    reply[4]=1
                    return plan.decode(reply)
                } finally { reply.fill(0) }
            } finally { bytes.fill(0) }
        }
    }
}
