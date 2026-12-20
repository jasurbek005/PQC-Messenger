package com.example.pqcmessenger.media

internal data class ChatAttachment(
    val key: String, val outgoing: Boolean, val anchor: Long,
    val size: Int, val delivered: Boolean, val outcome: String?
) {
    fun label(): String = when {
        !outgoing -> "Kontakt"
        delivered -> "✓✓ Yetkazildi"
        outcome == "STORED" -> "✓ Server qabul qildi"
        outcome == "REJECTED" -> "Rad etildi"
        outcome == "CANCELLED" -> "Bekor qilindi"
        outcome == "EXPIRED" -> "Muddati tugadi"
        else -> "Tasdiqlanmagan"
    }

    fun position(sequences: List<Long>): Int = sequences.count { it <= anchor }
}
