package com.example.pqcmessenger.lan
import com.example.pqcmessenger.wire.Confirmation
import com.example.pqcmessenger.crypto.PqcmSession

import com.example.pqcmessenger.crypto.PqcmV1
import com.example.pqcmessenger.crypto.PqcmV1.Role
import com.example.pqcmessenger.crypto.SecureMessageProcessor
import com.example.pqcmessenger.crypto.SecurePacketCodec
import java.io.DataInputStream
import java.security.GeneralSecurityException

private suspend fun reject(action: suspend () -> Unit) {
    try {
        action()
        error("Unexpected acceptance")
    } catch (_: GeneralSecurityException) {
        // Untrusted traffic failed closed.
    }
}

private class MemoryStore : PqcmSession.Store {
    var id: String? = null
    var next = 0L
    var last = -1L
    var failAfterWrite = false
    override suspend fun installNew(
        id: String, role: Role, send: ByteArray, receive: ByteArray
    ) {
        check(this.id == null)
        this.id = id
    }
    override suspend fun advance(id: String, outgoing: Boolean, expected: Long, next: Long) {
        check(id == this.id)
        check(expected == if (outgoing) this.next else last)
        if (outgoing) this.next = next else last = next
        check(!failAfterWrite)
    }
}

private suspend fun blocked(action: suspend () -> Unit) {
    try { action() } catch (_: IllegalStateException) { return }
    error("Expected state rejection")
}

// Synthetic M1–M4 fixture over stdin only. No application entry point.
suspend fun main() {
    val input = DataInputStream(System.`in`)
    val v = Array(9) {
        val n = input.readInt()
        require(n in 1..65602)
        ByteArray(n).also { input.readFully(it) }
    }
    val keys = Confirmation(v[0], v[1], v[2], v[3], v[4])
    val packet = v[5]
    val role = Role.RESPONDER
    val legacy = SecurePacketCodec.encode(
        SecureMessageProcessor.Packet("legacy-session", 0, ByteArray(64))
    )
    check(SecurePacketCodec.decode(legacy) != null)
    check(SecurePacketCodec.decode(packet) == null)
    for (bad in listOf(legacy, packet.copyOf(66), packet + 0.toByte(),
            packet.clone().also { it[it.lastIndex] = (it.last().toInt() xor 1).toByte() })) {
        reject {
            PqcmV1.openAndCommit(role, keys.sid, keys.i2r, null, bad) { error("Should not commit") }
        }
    }
    reject { PqcmV1.openAndCommit(role, keys.sid, keys.i2r, null, packet) { false } }
    reject {
        PqcmV1.openAndCommit(role, keys.sid, keys.i2r, null, packet) {
            throw GeneralSecurityException("Injected commit failure")
        }
    }
    var last: Long? = null
    val body = PqcmV1.openAndCommit(role, keys.sid, keys.i2r, last, packet) {
        check(it == 0L)
        last = it
        true
    }
    check(body.contentEquals(v[6]))
    reject { PqcmV1.openAndCommit(role, keys.sid, keys.i2r, last, packet) { error("Replay") } }
    check(PqcmV1.sealReserved(Role.INITIATOR, keys.sid, keys.i2r, 0, body).contentEquals(packet))
    val sid = keys.sid
    val store = MemoryStore()
    val session = PqcmSession.install(store, role, sid, keys)
    val other = PqcmSession.install(MemoryStore(), Role.INITIATOR, sid, keys)
    blocked { PqcmSession.install(store, role, sid, keys) }
    val broken = MemoryStore()
    val uncertain = PqcmSession.install(broken, role, sid, keys)
    val stale = MemoryStore()
    val diverged = PqcmSession.install(stale, role, sid, keys)
    keys.close()
    broken.failAfterWrite = true
    blocked { uncertain.receive(packet) }
    check(broken.last == 0L)
    blocked { uncertain.send(v[7]) }
    stale.next = 1
    blocked { diverged.send(v[7]) }
    stale.next = 0
    blocked { diverged.send(v[7]) }

    check(other.send(body).contentEquals(packet))
    check(session.receive(packet).contentEquals(body))
    reject { session.receive(packet) }
    val reply = session.send(v[7])
    check(other.receive(reply).contentEquals(v[7]))
    blocked { PqcmSession.install(store, role, sid, Confirmation(v[0], v[1], v[2], v[3], v[4])) }
    check(store.next == 1L && store.last == 0L)
    session.send(v[7]) // intentionally drop counter 1
    val maximum = session.send(v[8])
    check(other.receive(maximum).contentEquals(v[8]))
    session.close()
    other.close()
    blocked { session.send(v[7]) }
    blocked { other.receive(reply) }
    System.out.write(reply)
    System.out.write(maximum)
    System.out.flush()
}
