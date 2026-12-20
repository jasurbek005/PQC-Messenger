package com.example.pqcmessenger.ui

import com.example.pqcmessenger.media.MediaGrants
import org.junit.Assert.*
import org.junit.Test

class MediaPermissionTest {
    private fun b(n:Int) = ByteArray(32) { n.toByte() }
    private val a = MediaGrants.Route(b(1),b(2),b(3)+b(11)+b(7),b(12)+b(6),true)
    private val bRoute = MediaGrants.Route(b(2),b(1),b(4)+b(12)+b(6),b(11)+b(7),false)
    private val sender = MediaGrants(1000,null)
    private val receiver = MediaGrants(1000,null)
    private fun text(g: MediaGrants, now: Long = 1000L) =
        MediaPermissionText.describe(g.permissions(),now) { "time-$it" }

    @Test fun disabledByDefault() {
        assertFalse(sender.permissions().enabled)
        assertTrue(text(sender).contains("o‘chirilgan"))
    }
    @Test fun consentIsPerContact() {
        sender.optIn(true)
        assertFalse(receiver.permissions().enabled)
        assertTrue(text(sender).contains("kontakt tasdig‘i yo‘q"))
        assertNull(sender.permissions().sendingUntil)
    }
    @Test fun survivesRestart() {
        sender.optIn(true)
        assertEquals(sender.permissions(),MediaGrants(1001,sender.encode()).permissions())
    }
    @Test fun pendingIsNotConfirmed() {
        sender.optIn(true)
        sender.start(a)
        assertTrue(text(sender).contains("javob kutilmoqda"))
        assertFalse(text(sender).contains("tasdiqlangan"))
        assertFalse(text(sender,1600).contains("kutilmoqda"))
    }
    @Test fun directionalLabels() {
        sender.optIn(true)
        receiver.optIn(true)
        val q = sender.start(a)
        sender.confirm(a,q.id,receiver.answer(bRoute,q))
        assertTrue(text(sender).contains("Yuborish — tasdiqlangan · time-605800"))
        assertTrue(text(receiver).contains("Qabul qilish — ruxsat mavjud · time-605800"))
        assertNull(receiver.permissions().sendingUntil)
        assertNull(sender.permissions().receivingUntil)
    }
    @Test fun cancellationClearsPending() {
        sender.optIn(true)
        sender.start(a)
        sender.optIn(false)
        assertEquals(MediaGrants.Permissions(false,null,null,null),sender.permissions())
    }
    @Test fun expiredGrantHidden() {
        sender.optIn(true)
        receiver.optIn(true)
        val q = sender.start(a)
        sender.confirm(a,q.id,receiver.answer(bRoute,q))
        assertFalse(text(sender,605800).contains("tasdiqlangan"))
    }
    @Test fun warningBeforeRevoke() {
        assertTrue(MediaPermissionText.notice(true).contains("tiklash navbati"))
        assertTrue(MediaPermissionText.notice(false).contains("alohida"))
    }
}
