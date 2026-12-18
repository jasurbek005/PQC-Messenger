package com.example.pqcmessenger.ui

/** UI projection of MailStore.Row. Labels come from the store, not message text. */
internal data class MailDisplayRow(
    val incomingId: String?,
    val label: String,
    val text: String,
    val seen: Boolean
) {
    val outgoing: Boolean
        get() = when (label) {
            "✓✓ Ko‘rildi", "✓✓ Yetkazildi", "◷ Navbatda", "✓ Server qabul qildi" -> true
            else -> false
        }

    val receiptId: String?
        get() = incomingId?.takeIf { label == "Kontakt" }
}

/** Preserve the existing policy: the last line of an incoming message must be visible. */
internal fun lastLineFullyVisible(
    visibleTop: Int, visibleBottom: Int, lineTop: Int, lineBottom: Int
): Boolean = visibleBottom > visibleTop && lineBottom > lineTop &&
    lineTop >= visibleTop && lineBottom <= visibleBottom
