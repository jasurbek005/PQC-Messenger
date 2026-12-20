package com.example.pqcmessenger.media

import java.nio.ByteBuffer

/** Per-pin encrypted intent list. Never infer consent from an inbox or a READY row. */
internal class MediaRecovery(saved: ByteArray?) {
    class Item(id: ByteArray, grant: MediaGrants.Grant, offer: MediaWire.Offer?, val created: Long) {
        private val t = id.copyOf()
        private val q = grant.id.copyOf()
        private val until = grant.until
        private val body = offer?.manifest?.copyOf()
        private val size = offer?.size ?: 0
        private val expiry = offer?.expiry ?: 0L
        val outgoing get() = body == null
        val id get() = t.copyOf()
        val deadline = minOf(until,offer?.expiry ?: Long.MAX_VALUE)
        val key = MediaStoragePolicy.id(t)
        init {
            require(t.any { it.toInt() != 0 } && q.size == 32 && q.any { it.toInt() != 0 })
            require(created > 0 && deadline > created)
            if (offer != null) {
                require(t.contentEquals(offer.id))
                MediaStoragePolicy.validateManifest(offer.manifest)
                MediaLimits.count(size)
            }
        }
        fun offer() = MediaWire.Offer(id,expiry,size,checkNotNull(body).copyOf())
        fun valid(now: Long, grant: MediaGrants.Grant?) = now in created until deadline &&
            grant != null && grant.until == until && q.contentEquals(grant.id)
        fun same(other: Item) = t.contentEquals(other.t) && q.contentEquals(other.q) &&
            until == other.until && size == other.size && expiry == other.expiry &&
            body.contentEquals(other.body)
        fun write(b: ByteBuffer) {
            b.put(t).put(q).putLong(until).putLong(created).putLong(expiry).putInt(size)
                .putShort((body?.size ?: 0).toShort())
            if (body != null) b.put(body)
        }
    }
    private val rows = linkedMapOf<String,Item>()
    init {
        if (saved != null) {
            require(saved.size in 2..MAX_BYTES)
            val b = ByteBuffer.wrap(saved)
            require(b.get().toInt() == 1)
            val n = b.get().toInt()
            require(n in 0..MAX)
            repeat(n) {
                require(b.remaining() >= 94)
                val id = ByteArray(32).also { b.get(it) }
                val grant = MediaGrants.Grant(ByteArray(32).also { b.get(it) },b.long)
                val created = b.long
                val expires = b.long
                val size = b.int
                val len = b.short.toInt()
                require(len in 0..MediaLimits.MAX_SEALED_MANIFEST && len <= b.remaining())
                val offer = if (len == 0) {
                    require(size == 0 && expires == 0L)
                    null
                } else MediaWire.Offer(id,expires,size,ByteArray(len).also { b.get(it) })
                val item = Item(id,grant,offer,created)
                require(rows.put(item.key,item) == null)
            }
            require(!b.hasRemaining())
        }
    }
    fun items() = rows.values.toList()
    fun contains(item: Item) = rows[item.key]?.same(item) == true
    fun add(item: Item) {
        val old = rows[item.key]
        if (old != null) {
            check(old.same(item))
            return
        }
        check(rows.size < MAX)
        rows[item.key] = item
    }
    fun remove(item: Item) { if (contains(item)) rows.remove(item.key) }
    fun prune(now: Long, grant: (Boolean) -> MediaGrants.Grant?) {
        for (item in items()) if (!item.valid(now,grant(item.outgoing))) remove(item)
    }
    fun encode(): ByteArray {
        val b = ByteBuffer.allocate(MAX_BYTES)
        try {
            b.put(1).put(rows.size.toByte())
            rows.values.forEach { it.write(b) }
            return b.array().copyOf(b.position())
        } finally { b.array().fill(0) }
    }
    companion object {
        private const val MAX = 8
        private const val MAX_BYTES = 2 + MAX * (94 + MediaLimits.MAX_SEALED_MANIFEST)
        private val busy = mutableSetOf<String>()
        suspend fun <T> exclusive(id: ByteArray, action: suspend () -> T): T {
            val key = MediaStoragePolicy.id(id)
            synchronized(busy) { if (!busy.add(key)) throw MediaHttps.Failed(MediaHttps.Failure.BUSY) }
            try { return action() } finally { synchronized(busy) { busy.remove(key) } }
        }
    }
}
