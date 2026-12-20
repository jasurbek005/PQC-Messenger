package com.example.pqcmessenger.media

import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive

/** Foreground only. Listing authenticates metadata but never authorizes a GET. */
internal object MediaDownload {
    enum class Decision { ACCEPT, REJECT }
    enum class Outcome { RECEIPT_ACKNOWLEDGED, REJECTION_ACKNOWLEDGED }

    class Invitation private constructor(
        private val item: MediaWire.Offer, val metadata: MediaManifest,
        private val permission: ByteArray, private val until: Long
    ) {
        val deadline = minOf(until,item.expiry)
        val id get() = item.id.copyOf()
        fun matches(grant: MediaGrants.Grant) =
            grant.until == until && permission.contentEquals(grant.id)
        fun snapshot() = MediaWire.Offer(id,item.expiry,item.size,item.manifest.copyOf())

        companion object {
            fun inspect(raw: MediaWire.Offer, grant: MediaGrants.Grant, now: Long,
                        verify: (MediaWire.Offer) -> MediaManifest): Invitation {
                require(grant.id.size == 32 && grant.id.any { it.toInt() != 0 })
                require(now >= 0 && now < grant.until && now < raw.expiry)
                require(raw.id.size == 32 && raw.id.any { it.toInt() != 0 })
                MediaStoragePolicy.validateManifest(raw.manifest)
                val frozen = MediaWire.Offer(raw.id.copyOf(),raw.expiry,raw.size,raw.manifest.copyOf())
                val verified = verify(frozen)
                require(verified.size == frozen.size)
                return Invitation(frozen,verified,grant.id.copyOf(),grant.until)
            }
        }
    }

    interface Sink {
        fun inspect(item: MediaWire.Offer): MediaManifest
        fun start(item: MediaWire.Offer): Int
        fun append(id: ByteArray, index: Int, bytes: ByteArray)
        fun complete(id: ByteArray): ByteArray
        fun canReject(item: MediaWire.Offer): Boolean
        fun rejected(item: MediaWire.Offer)
    }

    private val busy = mutableSetOf<String>()

    suspend fun decide(invite: Invitation, decision: Decision, grant: MediaGrants.Grant,
        sink: Sink, now: () -> Long, allowed: () -> Boolean,
        exchange: suspend (MediaWire.Plan, Long) -> MediaWire.Result): Outcome {
        suspend fun guard() {
            currentCoroutineContext().ensureActive()
            check(invite.matches(grant) && now() < invite.deadline && allowed())
        }
        suspend fun ask(plan: MediaWire.Plan): MediaWire.Result {
            guard()
            val result = exchange(plan,invite.deadline)
            guard()
            return result
        }
        guard()
        val item = invite.snapshot()
        val key = MediaStoragePolicy.id(item.id)
        synchronized(busy) { check(busy.size < 2 && busy.add(key)) }
        try {
            val verified = sink.inspect(item)
            check(verified.encode().contentEquals(invite.metadata.encode()))
            guard()
            if (decision == Decision.REJECT) {
                check(sink.canReject(item))
                check(ask(MediaWire.Plan.reject(item.id)) === MediaWire.Ack)
                sink.rejected(item)
                return Outcome.REJECTION_ACKNOWLEDGED
            }
            val start = sink.start(item)
            check(start in 0..verified.count)
            for (i in start until verified.count) {
                val part = ask(MediaWire.Plan.get(item.id,item.size,i)) as? MediaWire.Chunk
                    ?: error("Expected encrypted chunk")
                check(part.index == i && part.sealedBytes.size == MediaStoragePolicy.sealedChunkLength(item.size,i))
                sink.append(item.id,i,part.sealedBytes)
            }
            guard()
            // Only the trusted sink verifies the whole digest and persists a single receipt.
            val proof = sink.complete(item.id)
            try {
                require(proof.size == MediaStoragePolicy.PROOF_BYTES)
                check(ask(MediaWire.Plan.complete(item.id,proof)) === MediaWire.Ack)
            } finally { proof.fill(0) }
            return Outcome.RECEIPT_ACKNOWLEDGED
        } finally { synchronized(busy) { busy.remove(key) } }
    }
}
