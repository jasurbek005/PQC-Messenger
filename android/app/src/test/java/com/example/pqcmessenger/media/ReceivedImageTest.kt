package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test

class ReceivedImageTest {
    private val key = ByteArray(32) { 9 }
    private val ctx = MediaContext(ByteArray(32){1},ByteArray(32){2},MediaContext.newTransferId())
    private val parts = mutableListOf<ByteArray>()
    private val saved = MediaSender(ctx,key).use {
        parts.add(it.sealChunk(ByteArray(MediaLimits.CHUNK){7}))
        parts.add(it.sealChunk(byteArrayOf(8)))
        it.finish("image/png","image.png")
    }

    private fun read(render: (ByteArray,String) -> Unit) {
        MediaReceiver(ctx,key,saved.sealedManifest).use { ReceivedImage.read(it,parts,render) }
    }

    @Test fun onlyPreviewImageTypes() {
        assertTrue(ReceivedImage.supported("image/jpeg"))
        assertTrue(ReceivedImage.supported("image/png"))
        assertFalse(ReceivedImage.supported("image/svg+xml"))
        assertFalse(ReceivedImage.supported("application/octet-stream"))
    }

    @Test fun repeatOpenAndClear() {
        repeat(2) {
            lateinit var buffer: ByteArray
            read { bytes,mime ->
                assertEquals("image/png",mime)
                assertEquals(MediaLimits.CHUNK+1,bytes.size)
                assertEquals(7,bytes.first().toInt())
                assertEquals(8,bytes.last().toInt())
                buffer = bytes
            }
            assertTrue(buffer.all { it.toInt() == 0 })
        }
    }

    @Test fun clearOnDecoderFailure() {
        lateinit var buffer: ByteArray
        val expected = IllegalStateException()
        val error = runCatching { read { bytes,_ -> buffer = bytes; throw expected } }.exceptionOrNull()
        assertSame(expected,error)
        assertTrue(buffer.all { it.toInt() == 0 })
    }

    @Test fun incompleteNeverRendered() {
        parts.removeAt(1)
        var called = false
        assertTrue(runCatching { read { _,_ -> called = true } }.isFailure)
        assertFalse(called)
    }

    @Test fun corruptFinalPartNeverRendered() {
        parts[1][0] = (parts[1][0].toInt() xor 1).toByte()
        var called = false
        assertTrue(runCatching { read { _,_ -> called = true } }.isFailure)
        assertFalse(called)
    }
}
