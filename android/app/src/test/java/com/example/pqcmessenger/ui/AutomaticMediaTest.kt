package com.example.pqcmessenger.ui

import com.example.pqcmessenger.media.*
import org.junit.Assert.*
import org.junit.Test

class AutomaticMediaTest {
    @Test fun retryBudget() {
        assertEquals(20000L,MediaTiming.next(0,0))
        assertEquals(4000L,MediaTiming.next(1,0))
        assertEquals(90000L,MediaTiming.next(6,0))
        assertEquals(120000L,MediaTiming.next(1,8))
    }
    @Test fun fileCannotChangeAfterSelection() {
        val data = byteArrayOf(1,2,3)
        val file = FileBinding(data,3,"test.txt")
        assertTrue(file.matches(data.copyOf(),3))
        assertFalse(file.matches(data,2))
        data[0] = 2
        assertFalse(file.matches(data,3))
    }
    @Test fun noPathOrExecutableExtension() {
        assertEquals("PQC-notes.pdf",FileBinding.exportName("notes.PDF"))
        assertTrue(FileBinding.exportName("a.apk").endsWith(".bin"))
        assertFalse(FileBinding.exportName("../a.pdf").contains('/'))
    }
    @Test(expected = IllegalArgumentException::class)
    fun overLimit() {
        val n = ImagePreviewPolicy.LIMIT + 1
        FileBinding(ByteArray(n),n,"big")
    }
    @Test fun documentRoundTripAndClear() {
        val key = ByteArray(32){9}
        val ctx = MediaContext(ByteArray(32){1},ByteArray(32){2},MediaContext.newTransferId())
        val data = byteArrayOf(4,7,9)
        val chunks = mutableListOf<ByteArray>()
        val saved = MediaSender(ctx,key).use {
            chunks.add(it.sealChunk(data.copyOf()))
            it.finish("application/octet-stream","hello.txt")
        }
        lateinit var observed: ByteArray
        MediaReceiver(ctx,key,saved.sealedManifest).use { reader ->
            ReceivedImage.readFile(reader,chunks) { bytes,meta ->
                assertEquals("hello.txt",meta.filename)
                assertArrayEquals(data,bytes)
                observed = bytes
            }
        }
        assertArrayEquals(ByteArray(3),observed)
    }
}
