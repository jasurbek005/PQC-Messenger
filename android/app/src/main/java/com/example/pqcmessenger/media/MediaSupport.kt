package com.example.pqcmessenger.media

import java.nio.ByteBuffer
import java.security.MessageDigest
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** C3-C transcript in original sender order. Not an opt-in or replay ledger.
 * Caller supplies the current pin, checked mailbox material and exact persisted Q.
 * Caller owns and wipes mailbox arrays. No secrets retained on this instance.
 */
internal class MediaSupport(
    sender: ByteArray, recipient: ByteArray, senderWriter: ByteArray,
    recipientWriter: ByteArray, challengeId: ByteArray, val expiry: Long, large:Boolean = false
) {
    private val q = challengeId.copyOf()
    private val header: ByteArray
    init {
        require(listOf(sender,recipient,senderWriter,recipientWriter,q).all { it.size == 32 })
        require(!sender.contentEquals(recipient) && !senderWriter.contentEquals(recipientWriter))
        require(q.any { it.toInt() != 0 } && expiry in 1..(Long.MAX_VALUE - 604200))
        val limits = ByteBuffer.allocate(18).putLong(expiry).putInt(if(large) 104857600 else MediaLimits.MAX_FILE)
            .putInt(MediaLimits.CHUNK).putShort((if(large) 800 else MediaLimits.MAX_CHUNKS).toShort()).array()
        header = (if(large) "PQCM/media/support/2" else "PQCM/media/support/1").toByteArray(Charsets.US_ASCII) + sender + recipient +
            MediaCrypto.hash(senderWriter) + MediaCrypto.hash(recipientWriter) + q + limits
    }

    private fun checkTime(now: Long) {
        require(now >= 0 && expiry - now in 1L..600L)
    }

    private fun mac(root: ByteArray, label: String, extra: ByteArray = byteArrayOf()): ByteArray {
        require(root.size == 32)
        val info = header + label.toByteArray(Charsets.US_ASCII)
        val key = MediaCrypto.hkdf(root, q, info, 32)
        try {
            val h = Mac.getInstance("HmacSHA256")
            h.init(SecretKeySpec(key,"HmacSHA256"))
            h.update(info)
            return h.doFinal(extra)
        } finally { key.fill(0) }
    }

    fun challenge(forward: ByteArray, now: Long): ByteArray {
        checkTime(now)
        return mac(forward,"/challenge")
    }

    fun reply(forward: ByteArray, reverse: ByteArray, tag: ByteArray, now: Long): ByteArray {
        require(tag.size == 32 && !MessageDigest.isEqual(forward,reverse))
        val expected = challenge(forward,now)
        require(MessageDigest.isEqual(expected,tag))
        return mac(reverse,"/reply",expected)
    }

    /** Returns the fixed upper bound only. Consume pending Q atomically before use. */
    fun verify(forward: ByteArray, reverse: ByteArray, saved: ByteArray,
               received: ByteArray, now: Long): Long {
        require(received.size == 32)
        require(MessageDigest.isEqual(reply(forward,reverse,saved,now),received))
        return expiry + 604200
    }

    companion object {
        /** Authenticate metadata only. No acceptance, chunk reads or journal mutations. */
        fun inspect(offer: MediaWire.Offer, sender: ByteArray, recipient: ByteArray,
                    forward: ByteArray, now: Long): MediaManifest {
            require(now >= 0 && now < offer.expiry)
            val t = offer.id.copyOf()
            require(t.any { it.toInt() != 0 })
            return MediaReceiver(MediaContext(sender,recipient,t),forward,offer.manifest).use {
                require(it.manifest.size == offer.size)
                it.manifest
            }
        }
    }
}
