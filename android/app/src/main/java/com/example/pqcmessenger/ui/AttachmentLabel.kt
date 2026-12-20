package com.example.pqcmessenger.ui

import java.util.Locale

/** Untrusted picker metadata for display only. Never use the name as a path. */
internal object AttachmentLabel {
    const val LIMIT = 2L * 1024 * 1024

    fun name(raw: String?, image: Boolean): String {
        val fallback = if (image) "Rasm" else "Hujjat"
        if (raw == null || raw.length !in 1..255) return fallback
        if (raw.any { ch ->
                ch == '/' || ch == '\\' || ch.isISOControl() ||
                    ch.category in setOf(CharCategory.FORMAT, CharCategory.LINE_SEPARATOR,
                        CharCategory.PARAGRAPH_SEPARATOR)
            }) return fallback
        val label = raw.trim()
        if (label.isBlank() || label == "." || label == ".." ||
            label.toByteArray(Charsets.UTF_8).size > 255) return fallback
        return label
    }

    fun size(bytes: Long?): String = when {
        bytes == null || bytes < 0L -> "Hajmi noma’lum"
        bytes == 0L -> "Fayl bo‘sh"
        bytes > LIMIT -> "2 MiB chegarasidan katta"
        bytes < 1024L -> "$bytes bayt"
        bytes < 1048576L -> String.format(Locale.ROOT, "%.1f KiB", bytes / 1024.0)
        else -> String.format(Locale.ROOT, "%.2f MiB", bytes / 1048576.0)
    }
}
