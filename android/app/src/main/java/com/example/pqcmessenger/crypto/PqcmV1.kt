package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.wire.HostPacket
import java.security.GeneralSecurityException
import javax.crypto.spec.SecretKeySpec

/**
 * Host-message/v1 only. Select from the authenticated session, never by probing
 * packets. The caller supplies the installed traffic key for this direction.
 * Do not reuse keys or counters from the old SecurePacketCodec profile.
 */
internal object PqcmV1 {
    enum class Role(val wire: Int) { INITIATOR(1), RESPONDER(2) }

    // Reserve durably before calling, and never reuse a reservation on failure.
    fun sealReserved(
        role: Role, sid: ByteArray, sendKey: ByteArray, counter: Long, body: ByteArray
    ): ByteArray {
        require(sendKey.size == 32)
        return HostPacket.seal(SecretKeySpec(sendKey, "AES"), role.wire, sid, counter, body)
    }

    // The callback must atomically advance this session's high-water mark only
    // if greater, even when two receivers read the same lastCounter snapshot.
    suspend fun openAndCommit(
        role: Role, sid: ByteArray, receiveKey: ByteArray, lastCounter: Long?,
        packet: ByteArray, commitIfGreater: suspend (Long) -> Boolean
    ): ByteArray {
        require(receiveKey.size == 32)
        require(lastCounter == null || lastCounter in 0L until HostPacket.LIMIT.toLong())
        val opened = HostPacket.open(
            SecretKeySpec(receiveKey, "AES"), role.wire, sid, lastCounter ?: -1L, packet
        )
        var accepted = false
        try {
            accepted = commitIfGreater(opened.counter)
            if (!accepted) throw GeneralSecurityException("Counter not committed")
            return opened.body
        } finally {
            if (!accepted) opened.body.fill(0)
        }
    }
}
