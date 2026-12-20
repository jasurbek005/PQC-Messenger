package com.example.pqcmessenger.ui

import com.example.pqcmessenger.media.MediaGrants

internal object MediaPermissionText {
    fun describe(state: MediaGrants.Permissions, now: Long, date: (Long) -> String): String {
        if (!state.enabled) return "Bu kontakt bilan media almashish o‘chirilgan. " +
            "Matnli xabarlar avvalgidek ishlaydi."
        fun valid(until: Long?) = until != null && until > now
        val send = when {
            valid(state.sendingUntil) -> "tasdiqlangan · " + date(checkNotNull(state.sendingUntil))
            valid(state.pendingUntil) -> "javob kutilmoqda · " + date(checkNotNull(state.pendingUntil))
            else -> "kontakt tasdig‘i yo‘q"
        }
        val receive = if (valid(state.receivingUntil))
            "ruxsat mavjud · " + date(checkNotNull(state.receivingUntil)) else "ruxsat so‘rovi yo‘q"
        return "Bu qurilmada ruxsat berilgan.\n\nYuborish — $send\nQabul qilish — $receive"
    }

    fun notice(enabled: Boolean) = if (enabled)
        "Bekor qilsangiz, bu kontaktning media ruxsatlari va tiklash navbati tozalanadi. " +
        "Oldin saqlangan fayllar o‘chmaydi."
    else "Ruxsat faqat shu kontaktga tegishli. Har bir faylni qabul qilishni alohida tanlaysiz."
}
