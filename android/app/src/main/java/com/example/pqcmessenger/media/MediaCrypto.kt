package com.example.pqcmessenger.media

import org.bouncycastle.crypto.digests.SHA256Digest
import org.bouncycastle.crypto.generators.HKDFBytesGenerator
import org.bouncycastle.crypto.params.HKDFParameters
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** Immutable wire context. Local UUID and revision are deliberately not wire fields. */
internal class MediaContext(sender: ByteArray, recipient: ByteArray, id: ByteArray) {
    private val salt = id.copyOf()
    private val common: ByteArray

    init {
        require(sender.size == 32 && recipient.size == 32 && id.size == 32)
        require(!sender.contentEquals(recipient))
        common = "PQCM/media/1".toByteArray(Charsets.US_ASCII) + sender + recipient + salt
    }

    val transferId: ByteArray get() = salt.copyOf()

    internal fun domain(label: String): ByteArray =
        common + label.toByteArray(Charsets.US_ASCII)

    internal fun key(root: ByteArray, label: String): ByteArray {
        require(root.size == 32)
        return MediaCrypto.hkdf(root, salt, domain(label), 32)
    }

    internal fun chunkAad(index: Int, length: Int): ByteArray =
        domain("/chunk") + ByteBuffer.allocate(8).putInt(index).putInt(length).array()

    companion object {
        /** C3 must durably reserve this random ID before any encryption. */
        fun newTransferId(): ByteArray {
            val rng = SecureRandom()
            val id = ByteArray(32)
            repeat(4) {
                rng.nextBytes(id)
                if (id.any { it.toInt() != 0 }) return id
            }
            error("Missing random ID")
        }
    }
}

internal object MediaCrypto {
    fun hkdf(ikm: ByteArray, salt: ByteArray, info: ByteArray, length: Int): ByteArray {
        require(length in 1..255 * 32)
        val hkdf = HKDFBytesGenerator(SHA256Digest())
        hkdf.init(HKDFParameters(ikm, salt, info))
        return ByteArray(length).also { hkdf.generateBytes(it, 0, it.size) }
    }

    fun hash(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

    fun chunkNonce(index: Int): ByteArray {
        require(index in 0 until MediaLimits.MAX_CHUNKS)
        return ByteBuffer.allocate(12).putInt(0).putLong(index.toLong()).array()
    }

    fun seal(key: ByteArray, nonce: ByteArray, aad: ByteArray, plain: ByteArray): ByteArray =
        crypt(Cipher.ENCRYPT_MODE, key, nonce, aad, plain)

    fun open(key: ByteArray, nonce: ByteArray, aad: ByteArray, sealed: ByteArray): ByteArray =
        crypt(Cipher.DECRYPT_MODE, key, nonce, aad, sealed)

    private fun crypt(mode: Int, key: ByteArray, nonce: ByteArray, aad: ByteArray, input: ByteArray): ByteArray {
        require(key.size == 32 && nonce.size == 12)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(mode, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
        cipher.updateAAD(aad)
        return cipher.doFinal(input)
    }
}
