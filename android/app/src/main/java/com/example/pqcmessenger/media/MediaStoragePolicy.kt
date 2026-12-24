package com.example.pqcmessenger.media

import java.nio.ByteBuffer
import java.util.UUID

internal enum class MediaDirection { OUTGOING, INCOMING }
internal enum class MediaStage { ENCODING, RECEIVING, READY, PROOF_RESERVED, PROOF_READY, DELIVERED, TOMBSTONE }

internal object MediaStoragePolicy {
    const val BUDGET = 32 * 1024 * 1024
    // Account for ciphertext and receipt overhead. Keep room for an outgoing reservation.
    const val INCOMING_SCOPE_BUDGET = BUDGET / 2
    class IncomingLimit : IllegalStateException("Incoming media quota reached")

    fun checkIncoming(total: Long, scoped: Long, size: Int) {
        require(scoped >= 0 && total >= scoped)
        val need = reserveBytes(size)
        if (total > BUDGET - reserveBytes(MediaLimits.MAX_FILE) - need ||
            scoped > INCOMING_SCOPE_BUDGET - need) throw IncomingLimit()
    }

    const val MAX_UNFINISHED = 2
    const val MAX_SCOPE_IDS = 4096
    const val MAX_IDS = 32768
    const val PROOF_BYTES = MediaLimits.RECEIPT + MediaLimits.TAG

    fun reserveBytes(size: Int): Int = size + MediaLimits.count(size) * MediaLimits.TAG +
        MediaLimits.MAX_SEALED_MANIFEST + PROOF_BYTES

    fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 255) }
    fun id(bytes: ByteArray): String {
        require(bytes.size == 32)
        return hex(bytes)
    }

    fun fingerprint(value: String): ByteArray {
        require(value.matches(Regex("[0-9a-f]{64}")))
        return ByteArray(32) { value.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    }

    fun sealedChunkLength(size: Int, index: Int) = MediaLimits.chunkLength(size, index) + MediaLimits.TAG

    fun validateManifest(body: ByteArray) {
        require(body.size in (MediaLimits.HEADER + 4 + MediaLimits.TAG)..MediaLimits.MAX_SEALED_MANIFEST)
    }
}

/** Local scope only. Never put UUID/revision or these hashes on the wire. */
internal class MediaScope(
    contact: UUID, revision: Long, local: String, peer: String, val direction: MediaDirection
) {
    val contactHash = contactHash(contact)
    val hash: String
    init {
        require(revision > 0 && local != peer)
        val raw = ByteBuffer.allocate(16 + 8 + 32 + 32 + 1)
            .putLong(contact.mostSignificantBits).putLong(contact.leastSignificantBits)
            .putLong(revision).put(MediaStoragePolicy.fingerprint(local))
            .put(MediaStoragePolicy.fingerprint(peer))
            .put(if (direction == MediaDirection.OUTGOING) 1.toByte() else 2.toByte()).array()
        hash = MediaStoragePolicy.hex(MediaCrypto.hash("PQCM/media/local-scope/1".toByteArray() + raw))
    }
    companion object {
        fun contactHash(contact: UUID): String = MediaStoragePolicy.hex(MediaCrypto.hash(
            "PQCM/media/local-contact/1".toByteArray() + ByteBuffer.allocate(16)
                .putLong(contact.mostSignificantBits).putLong(contact.leastSignificantBits).array()
        ))
    }
}
