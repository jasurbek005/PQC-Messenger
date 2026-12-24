package com.example.pqcmessenger.media

import java.security.MessageDigest

/** V2 blocking worker. Caller binds guard and transport to one current contact,
 * grant and endpoint. The transport must bound reads and return only HTTP 200 bodies.
 * No release or delivery claim is made here. */
internal class LargeMediaTransfer(
    private val ctx:MediaContext, private val kind:LargeMediaKind, private val size:Long,
    private val expiry:Long, private val now:()->Long, private val guard:()->Unit,
    private val exchange:(LargeMediaWire.Request)->ByteArray
) {
    private val plan=LargeMediaPlan(kind,size)
    private val wire=LargeMediaWire(ctx.transferId,plan)
    private fun checkLive(limit:Long) {
        guard()
        check(now() in 0L until minOf(expiry,limit)) { "V2 transfer expired" }
    }
    private fun ask(req:LargeMediaWire.Request,limit:Long):ByteArray {
        checkLive(limit)
        val response=exchange(req)
        checkLive(limit)
        return response
    }
    private fun status(req:LargeMediaWire.Request,limit:Long):LargeMediaWire.Status {
        val result=req.status(ask(req,limit))
        checkLive(result.deadline)
        return result
    }
    /** For a new transfer supply the previously persisted reservation. On ambiguous
     * results use resume, never silently reserve again. The digest is from trusted metadata. */
    fun upload(spool:LargeMediaSpool,sender:ByteArray,recipient:ByteArray,root:ByteArray,
               digest:ByteArray,reservation:Reservation?,progress:(Int,Int)->Unit):LargeMediaWire.Status {
        checkLive(expiry)
        require(digest.size==32)
        val expected=digest.copyOf()
        val bound=MediaContext(sender,recipient,ctx.transferId)
        require(bound.domain("/large").contentEquals(ctx.domain("/large")))
        val actual=spool.verify(sender,recipient,root,kind,size,ctx.transferId){ checkLive(expiry) }
        check(MessageDigest.isEqual(actual,expected)) { "Local media mismatch" }
        val initial=status(reservation?.request(wire) ?: wire.status(),expiry)
        if(initial.state !in 1..2) return initial
        val limit=minOf(expiry,initial.deadline)
        val outstanding=initial.missing.toMutableSet()
        progress(plan.count-outstanding.size,plan.count)
        for(i in initial.missing) {
            if(i !in outstanding) continue
            checkLive(limit)
            val reply=status(spool.retry(ctx.transferId,plan,i),limit)
            if(reply.state !in 1..2) return reply
            check(reply.deadline==initial.deadline && i !in reply.missing &&
                outstanding.containsAll(reply.missing)) { "Non-monotone progress" }
            outstanding.retainAll(reply.missing.toSet())
            progress(plan.count-outstanding.size,plan.count)
        }
        check(outstanding.isEmpty())
        val last=status(wire.commit(),limit)
        check(last.state in 3..7)
        return last
    }
    class Reservation(grant:ByteArray,metadata:ByteArray) {
        private val saved=grant.copyOf()
        private val sealed=metadata.copyOf()
        init { require(saved.size==32 && saved.any { it.toInt()!=0 } && sealed.size in 66..444) }
        fun request(wire:LargeMediaWire)=wire.reserve(saved,sealed)
    }
    /** Digest and expiry must have been validated against the peer's manifest.
     * A successful return means local verification only, never a server receipt. */
    fun download(inbox:LargeMediaInbox,root:ByteArray,digest:ByteArray):Int {
        checkLive(expiry)
        return inbox.receive(ctx,root,kind,size,digest,{ checkLive(expiry) }) { i ->
            val req=wire.get(i)
            req.chunk(ask(req,expiry))
        }
    }
}
