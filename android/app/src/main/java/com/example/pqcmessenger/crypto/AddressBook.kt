package com.example.pqcmessenger.crypto

import android.content.Context
import com.example.pqcmessenger.crypto.IdentityVault.Contact
import com.example.pqcmessenger.crypto.IdentityVault.LocalState
import com.example.pqcmessenger.crypto.IdentityVault.Pin

/** Display names are local. Pairing always uses the verified identity. */
internal class AddressBook(private val ctx: Context) {
    private val vault = AndroidIdentityVault.open(ctx)
    data class Item(val contact: Contact, val name: String) {
        val pin get() = contact.pin
        val short get() = DeviceId.short(pin.peer)
        val title get() = if (name.isEmpty()) short else "$name  •  $short"
        fun matches(query: String): Boolean {
            val q = query.trim()
            val compact = q.replace("-", "").replace(" ", "")
            return q.isEmpty() || name.contains(q,true) ||
                (compact.isNotEmpty() && pin.peer.contains(compact,true))
        }
    }

    private fun key(pin: Pin) = "contact13/${pin.contact}/${pin.local}/${pin.peer}"
    fun name(pin: Pin) = MailDisk.use(ctx) {
        MailDisk.read(it,key(pin))?.decodeToString(throwOnInvalidSequence = true).orEmpty()
    }
    fun list(): List<Item> {
        vault.openOrProvision()
        val contacts = vault.contacts()
        return MailDisk.use(ctx) { db ->
            contacts.map {
                Item(it, MailDisk.read(db,key(it.pin))?.decodeToString(throwOnInvalidSequence = true).orEmpty())
            }.sortedWith(compareBy<Item>({ it.contact.state != LocalState.ACTIVE }, { it.title.lowercase() }))
        }
    }

    fun rename(item: Item, input: String) {
        val value = input.trim()
        require(value.length <= 48 && value.none {
            it.isISOControl() || it.category == CharCategory.FORMAT ||
                it.category == CharCategory.LINE_SEPARATOR || it.category == CharCategory.PARAGRAPH_SEPARATOR
        })
        val bytes = value.encodeToByteArray(throwOnInvalidSequence = true)
        vault.withCurrent(item.pin) {
            MailDisk.use(ctx) { db ->
                if (value.isEmpty()) db.execSQL("DELETE FROM secrets WHERE k=?",arrayOf(key(item.pin)))
                else MailDisk.save(db,key(item.pin),bytes)
            }
        }
    }

    fun block(item: Item) = vault.setLocalState(item.contact,LocalState.BLOCKED)
    fun unblock(item: Item) {
        val pin = item.pin
        check(item.contact.state == LocalState.BLOCKED && item.contact in vault.contacts())
        // Persist invalidation before restoring access. A crash leaves the pin blocked.
        MailDisk.use(ctx) { db ->
            val key = "mail13/${pin.contact}/${pin.revision}/${pin.local}/${pin.peer}/media-grants-v1"
            val saved = MailDisk.read(db,key)
            val ledger = try {
                com.example.pqcmessenger.media.MediaGrants(System.currentTimeMillis()/1000, saved)
            } finally { saved?.fill(0) }
            ledger.optIn(false)
            val bytes = ledger.encode()
            try { MailDisk.save(db,key,bytes) } finally { bytes.fill(0) }
        }
        vault.setLocalState(item.contact,LocalState.ACTIVE)
    }

    fun beginRemoval(item: Item) {
        if (item.contact.state == LocalState.DELETING) {
            check(item.contact in vault.contacts())
        } else vault.setLocalState(item.contact,LocalState.DELETING)
    }

    // The vault retains DELETING until all stores have been cleaned. A
    // restart can retry this operation without restoring access to the pin.
    fun finishRemoval(pin: Pin) {
        check(Contact(pin,LocalState.DELETING) in vault.contacts())
        val prefix = "mail13/${pin.contact}/%"
        MailDisk.use(ctx) { db ->
            db.execSQL("DELETE FROM messages WHERE thread LIKE ?",arrayOf(prefix))
            db.execSQL("DELETE FROM mail_status WHERE thread LIKE ?",arrayOf(prefix))
            db.execSQL("DELETE FROM secrets WHERE k LIKE ? OR k=?",arrayOf(prefix,key(pin)))
        }
        com.example.pqcmessenger.media.AndroidMediaStorage.forget(ctx, pin.contact)
        AndroidLanHistory.forget(ctx,pin.contact)
        vault.finishDeletion(pin)
    }
}
