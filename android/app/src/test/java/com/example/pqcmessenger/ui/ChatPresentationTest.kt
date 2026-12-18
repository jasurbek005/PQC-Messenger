package com.example.pqcmessenger.ui

import org.junit.Assert.*
import org.junit.Test

class ChatPresentationTest {
    @Test fun allServerOutgoingLabelsStayOutgoing() {
        for (label in listOf("✓✓ Ko‘rildi", "✓✓ Yetkazildi", "◷ Navbatda", "✓ Server qabul qildi")) {
            val row = MailDisplayRow(null, label, "Kontakt", label == "✓✓ Ko‘rildi")
            assertTrue(row.outgoing)
            assertNull(row.receiptId)
        }
    }

    @Test fun incomingDirectionAndReceiptUseStoreMetadata() {
        val row = MailDisplayRow("id", "Kontakt", "✓✓ Ko‘rildi", false)
        assertFalse(row.outgoing)
        assertEquals("id", row.receiptId)
    }

    @Test fun seenIncomingWithoutIdDoesNotRequestAgain() {
        val row = MailDisplayRow(null, "Kontakt", "hello", false)
        assertFalse(row.outgoing)
        assertNull(row.receiptId)
    }

    @Test fun unknownLabelCannotAuthorizeReceipt() {
        val row = MailDisplayRow("id", "unknown", "hello", false)
        assertFalse(row.outgoing)
        assertNull(row.receiptId)
    }

    @Test fun entireLastLineIsRequired() {
        assertTrue(lastLineFullyVisible(20, 100, 20, 100))
        assertTrue(lastLineFullyVisible(0, 100, 40, 80))
        assertFalse(lastLineFullyVisible(21, 100, 20, 80))
        assertFalse(lastLineFullyVisible(0, 79, 20, 80))
        assertFalse(lastLineFullyVisible(0, 0, 0, 0))
        assertFalse(lastLineFullyVisible(0, 100, 80, 80))
    }
}
