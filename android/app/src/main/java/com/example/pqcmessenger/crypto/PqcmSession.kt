package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.wire.Confirmation
import com.example.pqcmessenger.wire.HostPacket
import java.util.concurrent.atomic.AtomicBoolean

/** A single live handle. A session ID alone cannot open or resume one. */
internal class PqcmSession private constructor(
    private val store: Store,
    private val id: String,
    private val sid: ByteArray,
    private val role: PqcmV1.Role,
    private val sendKey: ByteArray,
    private val receiveKey: ByteArray
) : AutoCloseable {
    interface Store {
        // Keys are borrowed only during this call. Never replace an existing SID.
        suspend fun installNew(id: String, role: PqcmV1.Role, send: ByteArray, receive: ByteArray)
        suspend fun advance(id: String, outgoing: Boolean, expected: Long, next: Long)
    }

    companion object {
        // The caller must authorize the exact SID and local role after peer,
        // signature, KEM and trust checks. Confirmation alone checks only MACs.
        suspend fun install(
            store: Store, role: PqcmV1.Role, authorizedSid: ByteArray, result: Confirmation
        ): PqcmSession {
            val sid = result.sid
            require(sid.contentEquals(authorizedSid))
            val id = "pqcm1:" + sid.joinToString("") { "%02x".format(it.toInt() and 255) }
            val first = role == PqcmV1.Role.INITIATOR
            val send = if (first) result.i2r else result.r2i
            var receive: ByteArray? = null
            var installed = false
            try {
                receive = if (first) result.r2i else result.i2r
                store.installNew(id, role, send, receive)
                val session = PqcmSession(store, id, sid, role, send, receive)
                installed = true
                return session
            } finally {
                if (!installed) {
                    send.fill(0)
                    receive?.fill(0)
                }
            }
        }
    }

    private val busy = AtomicBoolean()
    private var closed = false
    private var next = 0L
    private var last = -1L

    private fun invalidate() {
        closed = true
        sendKey.fill(0)
        receiveKey.fill(0)
    }

    // Fail fast on overlap, including reentrant calls from a store callback.
    private suspend fun <T> exclusive(action: suspend () -> T): T {
        check(busy.compareAndSet(false, true)) { "Session busy" }
        try {
            check(!closed) { "Session closed" }
            return action()
        } finally {
            busy.set(false)
        }
    }

    private suspend fun advance(outgoing: Boolean, expected: Long, value: Long) {
        var durable = false
        try {
            store.advance(id, outgoing, expected, value)
            durable = true
        } finally {
            if (!durable) invalidate()
        }
    }

    suspend fun send(body: ByteArray): ByteArray = exclusive {
        require(body.size in 1..HostPacket.MAX)
        check(next < HostPacket.LIMIT)
        val n = next
        advance(true, n, n + 1)
        next = n + 1 // never roll back a burned nonce, even on encryption failure
        PqcmV1.sealReserved(role, sid, sendKey, n, body)
    }

    suspend fun receive(packet: ByteArray): ByteArray = exclusive {
        PqcmV1.openAndCommit(role, sid, receiveKey, last.takeIf { it >= 0 }, packet) { n ->
            advance(false, last, n)
            last = n
            true
        }
    }

    override fun close() {
        check(busy.compareAndSet(false, true)) { "Session busy" }
        try { invalidate() } finally { busy.set(false) }
    }
}
