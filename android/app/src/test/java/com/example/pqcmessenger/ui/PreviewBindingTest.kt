package com.example.pqcmessenger.ui

import org.junit.Assert.*
import org.junit.Test

class PreviewBindingTest {
    @Test fun exactSnapshotAndSafeFilename() {
        val data = byteArrayOf(1,2,3,4)
        val binding = PreviewBinding(data,3,"image/png")
        assertTrue(binding.matches(data.copyOf(3),3,"image/png"))
        assertEquals("image.png",binding.filename)
        data[0] = 9
        assertFalse(binding.matches(data,3,"image/png"))
    }

    @Test fun rejectSizeAndTypeChanges() {
        val data = byteArrayOf(1,2,3)
        val binding = PreviewBinding(data,3,"image/jpeg")
        assertEquals("image.jpg",binding.filename)
        assertFalse(binding.matches(data,3,"image/png"))
        assertFalse(binding.matches(data,2,"image/jpeg"))
        assertFalse(binding.matches(data.copyOf(2),3,"image/jpeg"))
        assertFalse(binding.matches(data.copyOf(4),4,"image/jpeg"))
    }

    @Test(expected = IllegalStateException::class)
    fun rejectOtherTypes() {
        PreviewBinding(byteArrayOf(1),1,"application/octet-stream")
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectEmpty() {
        PreviewBinding(byteArrayOf(),0,"image/jpeg")
    }
}
