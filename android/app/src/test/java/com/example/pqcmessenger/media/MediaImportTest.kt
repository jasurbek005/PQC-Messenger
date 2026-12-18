package com.example.pqcmessenger.media

import java.io.ByteArrayInputStream
import java.io.InputStream
import org.junit.Assert.*
import org.junit.Test

class MediaImportTest {
    private val ctx = MediaContext(ByteArray(32), ByteArray(32) { 1 }, MediaContext.newTransferId())
    private val root = ByteArray(32) { 7 }
    private fun encode(input: InputStream, active: () -> Unit = {}) =
        MediaSender(ctx, root).use { sender ->
            val parts = MediaImport.encode(input, sender, active)
            val prepared = sender.finish("application/octet-stream", "test.bin")
            MediaReceiver(ctx, root, prepared.sealedManifest).use { reader ->
                parts.forEachIndexed { i, part ->
                    val bytes = reader.openChunk(i, part)
                    assertTrue(bytes.all { it == 0.toByte() })
                }
                reader.finish()
            }
            prepared.manifest.size
        }

    @Test fun shortReadsCombined() {
        val size = MediaLimits.CHUNK + 13
        val source = object : ByteArrayInputStream(ByteArray(size)) {
            override fun read(b: ByteArray, off: Int, len: Int) = super.read(b, off, minOf(19, len))
        }
        var checks = 0
        assertEquals(size, encode(source) { checks++ })
        assertEquals(2, checks)
    }
    @Test fun maximumAccepted() {
        assertEquals(MediaLimits.MAX_FILE, encode(ByteArray(MediaLimits.MAX_FILE).inputStream()))
    }
    @Test fun rejectsOversizeWithOneByteProbe() {
        val source = ByteArray(MediaLimits.MAX_FILE + 7).inputStream()
        try { encode(source); fail() } catch (_: IllegalArgumentException) {}
        assertEquals(6, source.available())
    }
    @Test fun emptyRejected() {
        try { encode(ByteArray(0).inputStream()); fail() } catch (_: IllegalArgumentException) {}
    }
    @Test fun stalledProviderRejected() {
        val broken = object : InputStream() {
            override fun read() = -1
            override fun read(b: ByteArray, off: Int, len: Int) = 0
        }
        try { encode(broken); fail() } catch (_: IllegalArgumentException) {}
    }
    @Test fun cancellationStopsBeforeNextChunk() {
        val source = ByteArray(MediaLimits.CHUNK + 5).inputStream()
        try { encode(source) { error("cancel") }; fail() } catch (_: IllegalStateException) {}
        assertEquals(5, source.available())
    }
}
