package com.example.pqcmessenger.media

import java.io.Closeable
import java.security.MessageDigest

/**
 * Offline, one-shot encoder. Reserve a fresh transfer ID durably before constructing
 * this instance. Do not recreate a sender with a previously used ID. Retry by reading
 * the exact saved ciphertext. Persistent reservation and spool are C3 responsibilities.
 */
internal class MediaSender(private val context: MediaContext, directionRoot: ByteArray) : Closeable {
    private val chunkKey = context.key(directionRoot, "/chunk")
    private val manifestKey = context.key(directionRoot, "/manifest")
    private val digest = MessageDigest.getInstance("SHA-256")
    private var total = 0
    private var next = 0
    private var shortChunk = false
    private var closed = false

    @Synchronized fun sealChunk(plain: ByteArray): ByteArray {
        check(!closed)
        require(!shortChunk && plain.size in 1..MediaLimits.CHUNK)
        require(next < MediaLimits.MAX_CHUNKS && total <= MediaLimits.MAX_FILE - plain.size)
        val snapshot = plain.copyOf()
        try {
            val result = MediaCrypto.seal(chunkKey, MediaCrypto.chunkNonce(next),
                context.chunkAad(next, snapshot.size), snapshot)
            digest.update(snapshot)
            total += snapshot.size
            next++
            shortChunk = snapshot.size < MediaLimits.CHUNK
            return result
        } catch (failure: Throwable) {
            close()
            throw failure
        } finally {
            snapshot.fill(0)
        }
    }

    /** Seal exactly one manifest and permanently close this encoder. */
    @Synchronized fun finish(mime: String, filename: String): MediaPrepared {
        check(!closed)
        try {
            val manifest = MediaManifest(total, digest.digest(), mime, filename)
            check(manifest.count == next)
            val plain = manifest.encode()
            try {
                val sealed = MediaCrypto.seal(manifestKey, ByteArray(12),
                    context.domain("/manifest"), plain)
                return MediaPrepared(manifest, sealed)
            } finally { plain.fill(0) }
        } finally { close() }
    }

    @Synchronized override fun close() {
        closed = true
        chunkKey.fill(0)
        manifestKey.fill(0)
        digest.reset()
    }
}

internal class MediaPrepared(val manifest: MediaManifest, sealed: ByteArray) {
    private val body = sealed.also {
        require(it.size == manifest.encode().size + MediaLimits.TAG)
    }.copyOf()
    val sealedManifest: ByteArray get() = body.copyOf()
}

/**
 * In-order verifier for a single transfer. Returned clear chunks are for the
 * private importer/hash pipeline only. Never expose them to preview/export
 * until finish succeeds AND encrypted storage is durably committed.
 */
internal class MediaReceiver(
    private val context: MediaContext,
    directionRoot: ByteArray,
    sealedManifest: ByteArray
) : Closeable {
    val manifest: MediaManifest
    private val manifestHash: ByteArray
    private val chunkKey: ByteArray
    private val digest = MessageDigest.getInstance("SHA-256")
    private var next = 0
    private var closed = false

    init {
        require(sealedManifest.size in (MediaLimits.HEADER + 4 + MediaLimits.TAG)..MediaLimits.MAX_SEALED_MANIFEST)
        val snapshot = sealedManifest.copyOf()
        val key = context.key(directionRoot, "/manifest")
        try {
            val plain = MediaCrypto.open(key, ByteArray(12), context.domain("/manifest"), snapshot)
            try { manifest = MediaManifest.decode(plain) } finally { plain.fill(0) }
            manifestHash = MediaCrypto.hash(snapshot)
        } finally { key.fill(0) }
        chunkKey = context.key(directionRoot, "/chunk")
    }

    @Synchronized fun openChunk(index: Int, sealed: ByteArray): ByteArray {
        check(!closed)
        try {
            require(index == next)
            val length = MediaLimits.chunkLength(manifest.size, index)
            require(sealed.size == length + MediaLimits.TAG)
            val plain = MediaCrypto.open(chunkKey, MediaCrypto.chunkNonce(index),
                context.chunkAad(index, length), sealed.copyOf())
            check(plain.size == length)
            digest.update(plain)
            next++
            return plain
        } catch (failure: Throwable) {
            close()
            throw failure
        }
    }

    @Synchronized fun finish(): MediaVerified {
        check(!closed)
        try {
            check(next == manifest.count) { "Missing media chunks" }
            val actual = digest.digest()
            val expected = manifest.digest
            check(MessageDigest.isEqual(actual, expected)) { "Media digest mismatch" }
            return MediaVerified(context, manifestHash, expected)
        } finally { close() }
    }

    @Synchronized override fun close() {
        closed = true
        chunkKey.fill(0)
        digest.reset()
    }
}

/** In-process verification result. It does not certify durable storage. */
internal class MediaVerified internal constructor(
    private val context: MediaContext,
    sealedHash: ByteArray,
    clearHash: ByteArray
) {
    private val binding = byteArrayOf(1, 1) + sealedHash.also {
        require(it.size == 32)
    } + clearHash.also { require(it.size == 32) }
    private var used = false

    /**
     * Caller must first durably commit the verified encrypted attachment and
     * reserve the proof nonce. Persist exact proof bytes before transmission.
     * This in-memory guard cannot prevent reuse across process restart.
     */
    @Synchronized fun sealReceiptAfterDurableCommit(reverseRoot: ByteArray): ByteArray {
        check(!used)
        used = true
        val key = context.key(reverseRoot, "/receipt")
        try {
            return MediaCrypto.seal(key, ByteArray(12), context.domain("/receipt"), binding)
        } finally { key.fill(0) }
    }
}

internal object MediaReceipt {
    /** Only this verification, with the sender's original frozen metadata, authenticates the proof. */
    fun verify(context: MediaContext, reverseRoot: ByteArray, original: MediaPrepared, proof: ByteArray) {
        require(proof.size == MediaLimits.RECEIPT + MediaLimits.TAG)
        val key = context.key(reverseRoot, "/receipt")
        try {
            val plain = MediaCrypto.open(key, ByteArray(12), context.domain("/receipt"), proof.copyOf())
            try {
                val expected = byteArrayOf(1, 1) + MediaCrypto.hash(original.sealedManifest) +
                    original.manifest.digest
                check(MessageDigest.isEqual(plain, expected)) { "Receipt binding mismatch" }
            } finally { plain.fill(0) }
        } finally { key.fill(0) }
    }
}
