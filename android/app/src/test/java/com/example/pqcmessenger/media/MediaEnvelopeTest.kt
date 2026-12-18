package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test
import java.nio.ByteBuffer

class MediaEnvelopeTest {
    private val sender = ByteArray(32) { it.toByte() }
    private val recipient = ByteArray(32) { (it + 32).toByte() }
    private val id = ByteArray(32) { (it + 64).toByte() }
    private val forward = ByteArray(32) { (it + 96).toByte() }
    private val reverse = ByteArray(32) { (it + 128).toByte() }
    private fun context() = MediaContext(sender, recipient, id)
    private val abc = "abc".toByteArray()

    private fun hex(s: String) = s.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
    private fun reject(block: () -> Unit) {
        try { block() } catch (_: Exception) { return }
        fail("Expected rejection")
    }
    private fun flip(bytes: ByteArray) = bytes.copyOf().also { it[0] = (it[0].toInt() xor 1).toByte() }

    private class Fixture(val prepared: MediaPrepared, val chunks: List<ByteArray>)
    private fun fixture(data: ByteArray = abc): Fixture = MediaSender(context(), forward).use { sealer ->
        val chunks = (0 until MediaLimits.count(data.size)).map { i ->
            val start = i * MediaLimits.CHUNK
            sealer.sealChunk(data.copyOfRange(start, start + MediaLimits.chunkLength(data.size, i)))
        }
        Fixture(sealer.finish("text/plain", "a.txt"), chunks)
    }
    private fun complete(f: Fixture, ctx: MediaContext = context()): MediaVerified =
        MediaReceiver(ctx, forward, f.prepared.sealedManifest).use { receiver ->
            f.chunks.forEachIndexed { i, bytes -> receiver.openChunk(i, bytes).fill(0) }
            receiver.finish()
        }

    @Test fun rfc5869KnownAnswer() {
        assertArrayEquals(hex("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865"),
            MediaCrypto.hkdf(ByteArray(22) { 0x0b }, hex("000102030405060708090a0b0c"),
                hex("f0f1f2f3f4f5f6f7f8f9"), 42))
    }

    @Test fun aes256GcmKnownAnswer() {
        val tag = MediaCrypto.seal(ByteArray(32), ByteArray(12), ByteArray(0), ByteArray(0))
        assertArrayEquals(hex("530f8afbc74536b9a963b4f1c4cb738b"), tag)
        assertArrayEquals(ByteArray(0), MediaCrypto.open(ByteArray(32), ByteArray(12), ByteArray(0), tag))
    }

    // Cross-checked with Python cryptography HKDF/AESGCM; fixed test keys only.
    @Test fun independentWireVector() {
        val f = fixture()
        assertArrayEquals(hex("50514d4601000000030001ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad0a0005746578742f706c61696e612e747874"), f.prepared.manifest.encode())
        assertArrayEquals(hex("21fcd6c3cec94bda01b1b60049d6755eea3abc"), f.chunks.single())
        assertArrayEquals(hex("0a13c891d156ea6fd64fb33a422897034eb5689e0e48c691c9240346494487a74eca71bbb7c1c2b98b641fae577ad0123aadf6308ee1c9fb82f0d9bcea34bfd04dee561212ab4b027d185f4d5d"), f.prepared.sealedManifest)
        val proof = complete(f).sealReceiptAfterDurableCommit(reverse)
        assertArrayEquals(hex("b77f94ae3b17a879747d4cb02c299ad3743571c9941cda24911a3d4877370196aa90a353e644443f64665202fd0c081ca4e1d5e6e18e451148069701899665c2ebf9812d2a3916ea06e45115f1fca639b5b2"), proof)
        MediaReceipt.verify(context(), reverse, f.prepared, proof)
    }

    @Test fun independentSecondChunkVector() {
        MediaSender(context(), forward).use {
            it.sealChunk(ByteArray(MediaLimits.CHUNK))
            assertArrayEquals(hex("653a92ab03924bc8f7f1116d271d62f2a67316"), it.sealChunk(abc))
            it.finish("text/plain", "a.txt")
        }
    }

    @Test fun sizeAndChunkBoundaries() {
        assertEquals(1, MediaLimits.count(1))
        assertEquals(1, MediaLimits.count(MediaLimits.CHUNK))
        assertEquals(2, MediaLimits.count(MediaLimits.CHUNK + 1))
        assertEquals(16, MediaLimits.count(MediaLimits.MAX_FILE))
        assertEquals(1, MediaLimits.chunkLength(MediaLimits.CHUNK + 1, 1))
        reject { MediaLimits.count(0) }
        reject { MediaLimits.count(MediaLimits.MAX_FILE + 1) }
        reject { MediaLimits.count(Int.MAX_VALUE) }
        reject { MediaLimits.chunkLength(1, -1) }
        reject { MediaLimits.chunkLength(1, 1) }
    }

    @Test fun maximumFileRoundTrip() {
        val data = ByteArray(MediaLimits.MAX_FILE) { (it * 17).toByte() }
        val f = fixture(data)
        assertEquals(16, f.chunks.size)
        assertEquals(MediaLimits.CHUNK + 16, f.chunks.last().size)
        MediaReceiver(context(), forward, f.prepared.sealedManifest).use { receiver ->
            f.chunks.forEachIndexed { i, blob ->
                assertArrayEquals(data.copyOfRange(i * MediaLimits.CHUNK, (i + 1) * MediaLimits.CHUNK),
                    receiver.openChunk(i, blob))
            }
            receiver.finish()
        }
    }

    @Test fun partialFinalChunkRoundTrip() {
        val data = ByteArray(MediaLimits.CHUNK + 7) { it.toByte() }
        val f = fixture(data)
        assertEquals(23, f.chunks.last().size)
        complete(f)
    }

    @Test fun emptyOrOversizeRejected() {
        MediaSender(context(), forward).use { reject { it.finish("text/plain", "a.txt") } }
        MediaSender(context(), forward).use { reject { it.sealChunk(ByteArray(0)) } }
        MediaSender(context(), forward).use { reject { it.sealChunk(ByteArray(MediaLimits.CHUNK + 1)) } }
        MediaSender(context(), forward).use {
            repeat(16) { _ -> it.sealChunk(ByteArray(MediaLimits.CHUNK)) }
            reject { it.sealChunk(byteArrayOf(1)) }
        }
    }

    @Test fun senderCannotAppendAfterShortChunkOrFinish() {
        MediaSender(context(), forward).use {
            it.sealChunk(abc)
            reject { it.sealChunk(abc) }
            it.finish("text/plain", "a.txt")
            reject { it.finish("text/plain", "a.txt") }
            reject { it.sealChunk(abc) }
        }
    }

    @Test fun closedEncoderCannotSeal() {
        val s = MediaSender(context(), forward)
        s.close()
        reject { s.sealChunk(abc) }
        reject { s.finish("text/plain", "a.txt") }
    }

    @Test fun unicodeAndMaxMetadata() {
        val m = MediaManifest(1, ByteArray(32), "image/png", "Rasm-ўзбек-🌿.png")
        assertEquals(m.filename, MediaManifest.decode(m.encode()).filename)
        val max = MediaManifest(1, ByteArray(32), "a/" + "b".repeat(125), "x".repeat(255))
        assertEquals(428, max.encode().size)
        assertEquals(max.mime, MediaManifest.decode(max.encode()).mime)
    }

    @Test fun unsafeFilenameRejected() {
        for (name in listOf("", " ", ".", "..", "../x", "a/b", "a\\b", "a\u0000b", "a\u202eb",
            "a\nb", "\ud800", "é".repeat(128))) {
            reject { MediaManifest(1, ByteArray(32), "text/plain", name) }
        }
    }

    @Test fun invalidMimeRejected() {
        for (mime in listOf("", "text", "a/", "a/b;foo=1", "a/é", "a/b c", "a/" + "b".repeat(126))) {
            reject { MediaManifest(1, ByteArray(32), mime, "x") }
        }
    }

    @Test fun parserRejectsInvalidHeaderAndTrailingBytes() {
        val bytes = fixture().prepared.manifest.encode()
        reject { MediaManifest.decode(bytes.copyOf().also { it[0] = 0 }) }
        reject { MediaManifest.decode(bytes.copyOf().also { it[4] = 2 }) }
        reject { MediaManifest.decode(bytes.copyOf().also { ByteBuffer.wrap(it).putInt(5, -1) }) }
        reject { MediaManifest.decode(bytes.copyOf().also { ByteBuffer.wrap(it).putShort(9, 2.toShort()) }) }
        reject { MediaManifest.decode(bytes + byteArrayOf(0)) }
        reject { MediaManifest.decode(bytes.copyOf(bytes.size - 1)) }
        reject { MediaManifest.decode(bytes.copyOf().also { it[43] = 127 }) }
        reject { MediaManifest.decode(bytes.copyOf().also { it[it.lastIndex] = 0xff.toByte() }) }
        reject { MediaManifest.decode(bytes.copyOf().also { it[44] = 0x7f }) }
    }

    @Test fun manifestCipherTamperAndTruncationRejected() {
        val f = fixture()
        val sealed = f.prepared.sealedManifest
        reject { MediaReceiver(context(), forward, flip(sealed)) }
        reject { MediaReceiver(context(), forward, sealed.copyOf(sealed.size - 1)) }
        reject { MediaReceiver(context(), forward, ByteArray(445)) }
    }

    @Test fun wrongContextOrRootRejected() {
        val f = fixture()
        val sealed = f.prepared.sealedManifest
        for (ctx in listOf(MediaContext(recipient, sender, id), MediaContext(flip(sender), recipient, id),
            MediaContext(sender, flip(recipient), id), MediaContext(sender, recipient, flip(id)))) {
            reject { MediaReceiver(ctx, forward, sealed) }
        }
        reject { MediaReceiver(context(), reverse, sealed) }
        reject { MediaContext(sender, sender, id) }
        reject { MediaContext(sender, recipient, ByteArray(31)) }
    }

    @Test fun modifiedChunkRejectedAndReceiverClosed() {
        val f = fixture()
        MediaReceiver(context(), forward, f.prepared.sealedManifest).use {
            reject { it.openChunk(0, flip(f.chunks.single())) }
            reject { it.openChunk(0, f.chunks.single()) }
            reject { it.finish() }
        }
    }

    @Test fun truncatedChunkRejected() {
        val f = fixture()
        MediaReceiver(context(), forward, f.prepared.sealedManifest).use {
            reject { it.openChunk(0, f.chunks.single().copyOf(18)) }
        }
    }

    @Test fun missingChunkRejected() {
        val f = fixture()
        MediaReceiver(context(), forward, f.prepared.sealedManifest).use {
            reject { it.finish() }
        }
    }

    @Test fun reorderAndDuplicateRejected() {
        val f = fixture(ByteArray(MediaLimits.CHUNK * 2))
        MediaReceiver(context(), forward, f.prepared.sealedManifest).use {
            reject { it.openChunk(1, f.chunks[1]) }
        }
        MediaReceiver(context(), forward, f.prepared.sealedManifest).use {
            it.openChunk(0, f.chunks[0])
            reject { it.openChunk(0, f.chunks[0]) }
        }
        MediaReceiver(context(), forward, f.prepared.sealedManifest).use {
            reject { it.openChunk(0, f.chunks[1]) } // equal size, wrong nonce and AAD
        }
    }

    @Test fun wrongWholeFileHashRejectedEvenWithValidGcm() {
        val f = fixture()
        val ctx = context()
        // Model malicious authenticated peer metadata, not a normal retry.
        val wrong = MediaManifest(3, ByteArray(32), "text/plain", "a.txt")
        val sealed = MediaCrypto.seal(ctx.key(forward, "/manifest"), ByteArray(12),
            ctx.domain("/manifest"), wrong.encode())
        MediaReceiver(ctx, forward, sealed).use {
            it.openChunk(0, f.chunks[0])
            reject { it.finish() }
        }
    }

    @Test fun authenticatedButMalformedManifestRejected() {
        val ctx = context()
        val encoded = fixture().prepared.manifest.encode().also { it[4] = 7 }
        val sealed = MediaCrypto.seal(ctx.key(forward, "/manifest"), ByteArray(12),
            ctx.domain("/manifest"), encoded)
        reject { MediaReceiver(ctx, forward, sealed) }
    }

    @Test fun immutableProofAndWrongDirectionRejected() {
        val f = fixture()
        val verified = complete(f)
        val proof = verified.sealReceiptAfterDurableCommit(reverse)
        MediaReceipt.verify(context(), reverse, f.prepared, proof)
        reject { verified.sealReceiptAfterDurableCommit(reverse) }
        reject { MediaReceipt.verify(context(), forward, f.prepared, proof) }
        reject { MediaReceipt.verify(context(), reverse, f.prepared, flip(proof)) }
        reject { MediaReceipt.verify(context(), reverse, f.prepared, proof.copyOf(81)) }
        reject { MediaReceipt.verify(MediaContext(sender, recipient, flip(id)), reverse, f.prepared, proof) }
    }

    @Test fun receiptBindsManifestCipherAndFileDigest() {
        val f = fixture()
        val proof = complete(f).sealReceiptAfterDurableCommit(reverse)
        val wrongCipher = MediaPrepared(f.prepared.manifest, flip(f.prepared.sealedManifest))
        reject { MediaReceipt.verify(context(), reverse, wrongCipher, proof) }
        val wrongDigest = MediaPrepared(MediaManifest(3, ByteArray(32), "text/plain", "a.txt"),
            f.prepared.sealedManifest)
        reject { MediaReceipt.verify(context(), reverse, wrongDigest, proof) }
    }

    @Test fun authenticatedWrongReceiptStatusRejected() {
        val f = fixture()
        val ctx = context()
        val wrong = byteArrayOf(1, 2) + MediaCrypto.hash(f.prepared.sealedManifest) + f.prepared.manifest.digest
        val proof = MediaCrypto.seal(ctx.key(reverse, "/receipt"), ByteArray(12), ctx.domain("/receipt"), wrong)
        reject { MediaReceipt.verify(ctx, reverse, f.prepared, proof) }
    }

    @Test fun defensiveCopiesAndStableRetryBytes() {
        val idCopy = id.copyOf()
        val ctx = MediaContext(sender, recipient, idCopy)
        idCopy.fill(0)
        ctx.transferId.fill(0)
        assertArrayEquals(id, ctx.transferId)
        val f = fixture()
        val old = f.prepared.sealedManifest
        val mutated = f.prepared.sealedManifest
        mutated.fill(0)
        assertArrayEquals(old, f.prepared.sealedManifest)
        val expected = f.prepared.manifest.digest
        f.prepared.manifest.digest.fill(0)
        assertArrayEquals(expected, f.prepared.manifest.digest)
        complete(f)
    }
}
