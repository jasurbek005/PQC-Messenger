package com.example.pqcmessenger

import com.example.pqcmessenger.media.MediaGrants
import org.junit.Assert.*
import org.junit.Test

class ChatPrivacyTest {
    @Test fun newMediaStartsWithoutDirectionalGrants() {
        val state = MediaGrants(1000,null).initializeForChat()
        assertTrue(state.enabled)
        assertNull(state.sendingUntil)
        assertNull(state.receivingUntil)
    }
    @Test fun persistedEmptyProbeIsNotRevocation() {
        val probe = MediaGrants(1000,null).encode()
        assertTrue(MediaGrants(1001,probe).initializeForChat().enabled)
    }
    @Test fun revokedMediaStaysOffAcrossReopens() {
        val ledger = MediaGrants(1000,null)
        ledger.optIn(true)
        ledger.optIn(false)
        var saved = ledger.encode()
        repeat(3) {
            val restored = MediaGrants(1001L + it * 700000L,saved)
            assertFalse(restored.initializeForChat().enabled)
            saved = restored.encode()
        }
    }
    @Test fun intentionalReenableStillWorks() {
        val ledger = MediaGrants(1000,null)
        ledger.optIn(false)
        ledger.optIn(true)
        assertTrue(ledger.initializeForChat().enabled)
    }
    @Test fun receiptDefaultWrittenOnce() {
        var saved: ByteArray? = null
        var writes = 0
        repeat(2) {
            assertTrue(ChatDefaults.initialReceipts(saved) { writes++; saved = byteArrayOf(1) })
        }
        assertEquals(1,writes)
    }
    @Test fun disabledOrMalformedReceiptNeverTurnsOn() {
        for (value in listOf(byteArrayOf(0),byteArrayOf(),byteArrayOf(1,0),byteArrayOf(2)))
            assertFalse(ChatDefaults.initialReceipts(value) { error("unexpected write") })
    }
    @Test fun noBackgroundRestartForExistingContact() {
        assertFalse(ChatDefaults.backgroundForChat(false,false) { error("unexpected restart") })
    }
    @Test fun existingJobNotReplaced() {
        assertTrue(ChatDefaults.backgroundForChat(true,true) { error("duplicate") })
    }
    @Test fun firstPairingCanScheduleOnce() {
        var attempts = 0
        for (first in listOf(true,false))
            assertFalse(ChatDefaults.backgroundForChat(first,false) { attempts++; false })
        assertEquals(1,attempts)
    }
}
