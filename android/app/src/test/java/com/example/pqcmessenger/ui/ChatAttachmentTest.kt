package com.example.pqcmessenger.ui

import com.example.pqcmessenger.media.ChatAttachment
import org.junit.Assert.*
import org.junit.Test

class ChatAttachmentTest {
    private val photo = ChatAttachment("id",true,12L,500,false,null)
    @Test fun firstPhoto() {
        assertEquals(0,photo.position(emptyList()))
        assertEquals(0,photo.copy(anchor=0).position(listOf(5L)))
    }
    @Test fun betweenMessages() {
        assertEquals(2,photo.position(listOf(3L,12L,20L)))
        assertEquals(2,photo.position(listOf(3L,12L,20L,21L)))
    }
    @Test fun historyTrimmed() {
        assertEquals(0,photo.position(listOf(16L,19L)))
        assertEquals(1,photo.position(listOf(12L,19L)))
    }
    @Test fun deliveryNeedsProof() {
        assertEquals("Tasdiqlanmagan",photo.label())
        assertEquals("✓ Server qabul qildi",photo.copy(outcome="STORED").label())
        assertEquals("✓✓ Yetkazildi",photo.copy(delivered=true).label())
        assertEquals("Kontakt",photo.copy(outgoing=false).label())
    }
    @Test fun terminalStates() {
        assertEquals("Rad etildi",photo.copy(outcome="REJECTED").label())
        assertEquals("Bekor qilindi",photo.copy(outcome="CANCELLED").label())
        assertEquals("Muddati tugadi",photo.copy(outcome="EXPIRED").label())
    }
}
