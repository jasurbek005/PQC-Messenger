package com.example.pqcmessenger.media

import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import java.nio.ByteBuffer

/** One explicit foreground action. No polling loop, automatic downloads or plaintext input. */
internal object MediaUpload {
    enum class Outcome { STORED, DELIVERED, REJECTED, CANCELLED, EXPIRED }
    class Ticket(id: ByteArray, grant: ByteArray, val until: Long) {
        private val t = id.copyOf()
        private val q = grant.copyOf()
        init {
            require(t.size == 32 && t.any { it.toInt() != 0 })
            require(q.size == 32 && q.any { it.toInt() != 0 })
            require(until > 0)
        }
        val id get() = t.copyOf()
        val challenge get() = q.copyOf()
        fun matches(g: MediaGrants.Grant?) = g != null && g.until == until && q.contentEquals(g.id)
        fun encode(): ByteArray = ByteBuffer.allocate(73).put(1).put(t).put(q).putLong(until).array()
        companion object {
            fun read(data: ByteArray): Ticket {
                require(data.size == 73 && data[0].toInt() == 1)
                return Ticket(data.copyOfRange(1,33),data.copyOfRange(33,65),ByteBuffer.wrap(data).getLong(65))
            }
        }
    }

    /** Recheck every saved chunk and the digest before sending any bytes. */
    fun verify(context: MediaContext, root: ByteArray, saved: MediaJournal.Snapshot): Int =
        MediaReceiver(context,root,saved.manifest).use { r ->
            require(saved.chunks.size == r.manifest.count)
            saved.chunks.forEachIndexed { i, c -> r.openChunk(i,c).fill(0) }
            r.finish()
            r.manifest.size
        }

    /** On recovery STATUS comes first. Never create a new reservation after an ambiguous 404.
     * An explicit retry of the original RESERVE uses the same ticket and frozen manifest.
     */
    suspend fun run(ticket: Ticket, saved: MediaJournal.Snapshot, size: Int, resume: Boolean,
        allowed: () -> Boolean, now: () -> Long,
        exchange: suspend (MediaWire.Plan, Long) -> MediaWire.Result,
        confirm: (ByteArray) -> Unit): Outcome {
        val count = MediaLimits.count(size)
        require(saved.chunks.size == count)
        saved.chunks.forEachIndexed { i, c ->
            require(c.size == MediaStoragePolicy.sealedChunkLength(size,i))
        }
        val full = (1 shl count) - 1
        val t = ticket.id
        var limit = ticket.until
        var deadline: Long? = null
        var mask = 0
        suspend fun request(plan: MediaWire.Plan, required: Int = 0): Outcome? {
            currentCoroutineContext().ensureActive()
            check(allowed() && now() < limit)
            val status = exchange(plan,limit) as? MediaWire.Status ?: error("Expected media status")
            currentCoroutineContext().ensureActive()
            check(allowed() && now() < limit)
            if (status.state in 4..7) {
                check(status.mask == 0)
                if (status.state == 4) {
                    val proof = checkNotNull(status.proof)
                    require(proof.size == MediaStoragePolicy.PROOF_BYTES)
                    confirm(proof)
                    return Outcome.DELIVERED
                }
                check(status.proof == null)
                return when (status.state) {
                    5 -> Outcome.REJECTED
                    6 -> Outcome.CANCELLED
                    else -> Outcome.EXPIRED
                }
            }
            check(status.proof == null && status.state in 1..3)
            check(status.deadline > now() && (deadline == null || deadline == status.deadline))
            deadline = status.deadline
            limit = minOf(limit,status.deadline)
            check(status.mask in 0..full && (status.mask and mask) == mask)
            check((status.mask and required) == required)
            check((status.state == 1) == (status.mask == 0))
            mask = status.mask
            if (status.state == 3) {
                check(mask == full)
                return Outcome.STORED
            }
            return null
        }

        val first = if (resume) MediaWire.Plan.status(MediaWire.Op.STATUS,t,size)
            else MediaWire.Plan.reserve(t,ticket.challenge,size,saved.manifest)
        request(first)?.let { return it }
        for (i in 0 until count) {
            val bit = 1 shl i
            if ((mask and bit) == 0) {
                request(MediaWire.Plan.put(t,size,i,saved.chunks[i]),bit)?.let { return it }
            }
        }
        check(mask == full)
        return checkNotNull(request(MediaWire.Plan.status(MediaWire.Op.COMMIT,t,size)))
    }
}
