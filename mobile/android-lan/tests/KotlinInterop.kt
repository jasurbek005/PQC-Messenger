package com.example.pqcmessenger.lan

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
    System.out.write(PqcmV1.sealReserved(role, keys.sid, keys.r2i, 0, v[7]))
    System.out.write(PqcmV1.sealReserved(role, keys.sid, keys.r2i, 2, v[8]))
    System.out.flush()
}
