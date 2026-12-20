package com.example.pqcmessenger.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class AttachmentLabelTest {
    @Test fun names() {
        assertEquals("O‘zbekcha 📷.jpg", AttachmentLabel.name(" O‘zbekcha 📷.jpg ", true))
    }
    @Test fun fallback() {
        assertEquals("Hujjat", AttachmentLabel.name(null, false))
        assertEquals("Rasm", AttachmentLabel.name("  ", true))
    }
    @Test fun paths() {
        listOf(".", "..", "../x", "a\\b").forEach { assertEquals("Hujjat", AttachmentLabel.name(it,false)) }
    }
    @Test fun controls() {
        listOf("x\ny", "x\u202Egpj", "q\u0000", "a\u2028b").forEach {
            assertEquals("Rasm", AttachmentLabel.name(it,true))
        }
    }
    @Test fun byteLimit() {
        assertEquals("Hujjat", AttachmentLabel.name("й".repeat(128), false))
    }
    @Test fun unknownOrEmpty() {
        assertEquals("Hajmi noma’lum", AttachmentLabel.size(null))
        assertEquals("Hajmi noma’lum", AttachmentLabel.size(-1L))
        assertEquals("Fayl bo‘sh", AttachmentLabel.size(0L))
    }
    @Test fun sizes() {
        assertEquals("17 bayt", AttachmentLabel.size(17))
        assertEquals("1.0 KiB", AttachmentLabel.size(1024))
        assertEquals("2.00 MiB", AttachmentLabel.size(2097152))
        assertEquals("2 MiB chegarasidan katta", AttachmentLabel.size(2097153))
    }
}
