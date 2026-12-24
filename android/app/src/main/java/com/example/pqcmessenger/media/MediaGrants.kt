package com.example.pqcmessenger.media

import java.nio.ByteBuffer
import java.security.MessageDigest

/** One encrypted MailDisk value per pin. Mutate only inside a current-pin transaction.
 * A grant authorizes negotiation of media, never acceptance of a particular file.
 */
internal class MediaGrants(private val now: Long, saved: ByteArray?, private val large:Boolean=false) {
    private val format=if(large) 2 else 1
    private class Row(val q: ByteArray, val expiry: Long, val tag: ByteArray,
                      var answer: ByteArray? = null)
    private class Dead(val q: ByteArray, val until: Long)
    private var enabled = false
    private var cutoff = 0L
    private var sent: Row? = null
    private var received: Row? = null
    private val dead = mutableListOf<Dead>()
    private val retention = 604800L

    init {
        require(now in 1L..9007199254740991L)
        if (saved != null) {
            require(saved.size in 21..4096)
            val b = ByteBuffer.wrap(saved)
            fun byte() = b.get().toInt() and 255
            fun bytes() = ByteArray(32).also { b.get(it) }
            fun id() = bytes().also { require(it.any { v -> v.toInt() != 0 }) }
            require(byte() == format)
            enabled = when (byte()) { 0 -> false; 1 -> true; else -> error("Invalid opt-in") }
            val last = b.long
            require(last in 1..now)
            cutoff = b.long
            require(cutoff in 0..last)
            fun row(incoming: Boolean): Row? {
                val mode = byte()
                if (mode == 0) return null
                require(enabled && (mode == 2 || (!incoming && mode == 1)))
                val q = id()
                val expiry = b.long
                require(expiry in 601..last+600)
                return Row(q,expiry,bytes(),if (mode == 2) bytes() else null)
            }
            sent = row(false)
            received = row(true)
            val n = byte()
            require(n <= 80 && b.remaining() == n * 40)
            repeat(n) {
                val q = id()
                val until = b.long
                require(until in 1..last+retention+600)
                if (until > now) dead.add(Dead(q,until))
            }
            fun live(r: Row?): Row? {
                if (r == null) return null
                if (now < r.expiry + (if (r.answer == null) 0L else 604200L)) return r
                retire(r)
                return null
            }
            sent = live(sent)
            received = live(received)
        }
    }

    private fun retire(r: Row?) {
        if (r != null && now < r.expiry + retention) {
            check(dead.size < 80)
            dead.add(Dead(r.q,r.expiry + retention))
        }
    }

    /** No identifiers, keys or authentication tags cross the UI boundary. */
    data class Permissions(val enabled: Boolean, val sendingUntil: Long?,
                           val receivingUntil: Long?, val pendingUntil: Long?)

    fun permissions() = Permissions(enabled, grant(true)?.until, grant(false)?.until,
        sent?.takeIf { it.answer == null }?.expiry)

    // Probing a grant may persist an empty ledger. Only optIn(false) sets cutoff.
    fun initializeForChat(): Permissions {
        if (!enabled && cutoff == 0L) optIn(true)
        return permissions()
    }

    fun optIn(value: Boolean) {
        if (!value) {
            retire(sent)
            retire(received)
            sent = null
            received = null
            cutoff = now
        }
        enabled = value
    }

    fun encode(): ByteArray {
        val b = ByteBuffer.allocate(4096)
        try {
            b.put(format.toByte()).put(if (enabled) 1 else 0).putLong(now).putLong(cutoff)
            fun write(r: Row?) {
                if (r == null) { b.put(0); return }
                b.put(if (r.answer == null) 1 else 2).put(r.q).putLong(r.expiry).put(r.tag)
                r.answer?.let { b.put(it) }
            }
            write(sent)
            write(received)
            b.put(dead.size.toByte())
            for (d in dead) b.put(d.q).putLong(d.until)
            return b.array().copyOf(b.position())
        } finally { b.array().fill(0) }
    }

    private fun fresh(q: ByteArray) {
        require(q.size == 32 && q.any { it.toInt() != 0 })
        check(dead.size < 78 && dead.none { it.q.contentEquals(q) })
        check(listOfNotNull(sent,received).none { it.q.contentEquals(q) })
    }

    /** Retry the exact persisted challenge. No mutation is published before commit. */
    fun start(route: Route): MediaWire.Challenge {
        check(enabled)
        val r = sent ?: run {
            val q = MediaContext.newTransferId()
            fresh(q)
            val expiry = now + 600
            Row(q,expiry,route.support(q,expiry,large).challenge(route.forward,now)).also { sent = it }
        }
        check(r.answer == null)
        return MediaWire.Challenge(r.q.copyOf(),r.expiry,r.tag.copyOf())
    }

    fun confirm(route: Route, id: ByteArray, reply: ByteArray) {
        check(enabled)
        val r = checkNotNull(sent)
        check(r.answer == null && r.q.contentEquals(id))
        require(reply.size == 32)
        val answer = reply.copyOf()
        route.support(r.q,r.expiry,large).verify(route.forward,route.reverse,r.tag,answer,now)
        r.answer = answer
    }

    fun answer(route: Route, challenge: MediaWire.Challenge): ByteArray {
        check(enabled)
        require(challenge.id.size == 32 && challenge.tag.size == 32)
        val q = challenge.id.copyOf()
        val expiry = challenge.expiry
        require(expiry > now && expiry <= now + 600 && expiry - 600 > cutoff)
        val tag = challenge.tag.copyOf()
        val old = received
        if (old != null) {
            require(old.q.contentEquals(q) && old.expiry == expiry && MessageDigest.isEqual(old.tag,tag))
            return checkNotNull(old.answer).copyOf()
        }
        fresh(q)
        val reply = route.support(q,expiry,large).reply(route.forward,route.reverse,tag,now)
        received = Row(q,expiry,tag,reply)
        return reply.copyOf()
    }

    class Grant(val id: ByteArray, val until: Long)
    fun grant(outgoing: Boolean): Grant? {
        val r = (if (outgoing) sent else received) ?: return null
        if (!enabled || r.answer == null) return null
        return Grant(r.q.copyOf(),r.expiry + 604200)
    }

    /** Transient view over fresh mailbox copies. Wipe slices when the action exits. */
    class Route(local: ByteArray, peer: ByteArray, own: ByteArray, remote: ByteArray,
                outgoing: Boolean) : java.io.Closeable {
        init { require(own.size == 96 && remote.size == 64 && local.size == 32 && peer.size == 32) }
        private val sender = if (outgoing) local else peer
        private val recipient = if (outgoing) peer else local
        private val mine = own.copyOfRange(32,64)
        private val theirs = remote.copyOfRange(0,32)
        private val sw = if (outgoing) mine else theirs
        private val rw = if (outgoing) theirs else mine
        val forward = if (outgoing) remote.copyOfRange(32,64) else own.copyOfRange(64,96)
        val reverse = if (outgoing) own.copyOfRange(64,96) else remote.copyOfRange(32,64)
        fun support(q: ByteArray, expiry: Long, large:Boolean=false) = MediaSupport(sender,recipient,sw,rw,q,expiry,large)
        override fun close() {
            mine.fill(0); theirs.fill(0); forward.fill(0); reverse.fill(0)
        }
    }
}
