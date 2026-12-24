package com.example.pqcmessenger

import java.util.concurrent.CancellationException

/** A failed scheduler must not disable visible-message receipts or foreground chat. */
internal data class ChatDefaults(val background: Boolean, val receipts: Boolean) {
    companion object {
        private fun attempt(enable: () -> Boolean): Boolean = try {
            enable()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            false
        }

        fun initialReceipts(saved: ByteArray?, initialize: () -> Unit): Boolean {
            if (saved != null) return saved.singleOrNull() == 1.toByte()
            initialize()
            return true
        }

        fun backgroundForChat(first: Boolean, active: Boolean, schedule: () -> Boolean): Boolean =
            active || (first && schedule())

        fun enable(background: () -> Boolean, receipts: () -> Boolean) =
            ChatDefaults(attempt(background),attempt(receipts))
    }
}
