package com.example.pqcmessenger.media

import java.io.InputStream
import java.nio.ByteBuffer
import java.security.MessageDigest

/** Offline staging only. No v1 packet, grant or receipt is produced here.
 * The store must reserve each fresh ID durably and never reuse it, including on failure.
 * Resume by loading saved ciphertext. Never publish partial staging data.
 */
internal object LargeMediaCodec {
    interface Staging {
        fun reserve(id: ByteArray)
        fun put(index: Int, sealed: ByteArray)
        fun commit()
        fun abort()
    }

    private fun label(kind: LargeMediaKind) = when (kind) {
        LargeMediaKind.IMAGE -> "/large/1/image"
        LargeMediaKind.AUDIO -> "/large/1/audio"
        LargeMediaKind.DOCUMENT -> "/large/1/document"
        LargeMediaKind.VIDEO -> "/large/1/video"
    }

    private fun aad(ctx: MediaContext, kind: LargeMediaKind, plan: LargeMediaPlan, i: Int) =
        ctx.domain(label(kind)) + ByteBuffer.allocate(20).putLong(plan.size)
            .putInt(plan.count).putInt(i).putInt(plan.length(i)).array()

    // Separate key per group of 16. Reuse the existing bounded nonce encoding.
    private fun group(ctx: MediaContext, root: ByteArray, kind: LargeMediaKind, index: Int) =
        ctx.key(root,label(kind) + "/group/" + (index / 16))

    fun stage(sender: ByteArray, recipient: ByteArray, root: ByteArray, kind: LargeMediaKind,
              size: Long, input: InputStream, sink: Staging, active: () -> Unit): ByteArray {
        val plan = LargeMediaPlan(kind,size)
        val ctx = MediaContext(sender,recipient,MediaContext.newTransferId())
        require(root.size == 32)
        active()
        sink.reserve(ctx.transferId)
        try {
            plan.stream(input,active) { i,buffer,n ->
                val key = group(ctx,root,kind,i)
                val plain = buffer.copyOf(n)
                val sealed = try {
                    MediaCrypto.seal(key,MediaCrypto.chunkNonce(i % 16),aad(ctx,kind,plan,i),plain)
                } finally { key.fill(0); plain.fill(0) }
                active()
                sink.put(i,sealed)
            }
            active()
            sink.commit()
            return ctx.transferId
        } catch (failure: Throwable) {
            try { sink.abort() } catch (cleanup: Exception) { failure.addSuppressed(cleanup) }
            throw failure
        }
    }

    /** Verify a complete immutable snapshot, returning only its local digest.
     * Caller must supply trusted metadata. No clear bytes reach UI or disk. */
    fun verify(ctx: MediaContext, root: ByteArray, kind: LargeMediaKind, size: Long,
               active: () -> Unit, load: (Int) -> ByteArray): ByteArray {
        val plan = LargeMediaPlan(kind,size)
        val digest = MessageDigest.getInstance("SHA-256")
        for (i in 0 until plan.count) {
            active()
            val sealed = load(i)
            require(sealed.size == plan.length(i) + MediaLimits.TAG)
            val key = group(ctx,root,kind,i)
            val plain = try {
                MediaCrypto.open(key,MediaCrypto.chunkNonce(i % 16),aad(ctx,kind,plan,i),sealed)
            } finally { key.fill(0) }
            try { digest.update(plain) } finally { plain.fill(0) }
        }
        active()
        return digest.digest()
    }
}
