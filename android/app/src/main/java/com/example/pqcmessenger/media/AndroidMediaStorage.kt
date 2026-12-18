package com.example.pqcmessenger.media

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Single-process owner. Lock order: vault, storage owner, journal. */
internal object AndroidMediaStorage {
    private const val ALIAS = "pqcm_media_journal_v1"
    private val label = "PQCM/media/journal/1".toByteArray(Charsets.US_ASCII)
    private var journal: MediaJournal? = null

    @Synchronized fun forget(context: Context, contact: java.util.UUID) {
        // Do not provision a new key or journal just to remove a text-only contact.
        if (journal == null && !File(context.applicationContext.noBackupFilesDir, "media14.sqlite").exists()) {
            val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            check(!keys.containsAlias(ALIAS)) { "Missing media ledger" }
            return
        }
        open(context).forgetContact(contact)
    }

    @Synchronized fun open(context: Context): MediaJournal {
        journal?.let { return it }
        val file = File(context.applicationContext.noBackupFilesDir, "media14.sqlite")
        return openFile(file, ALIAS).also { journal = it }
    }

    internal fun isolated(context: Context, id: java.util.UUID): MediaJournal =
        openFile(File(context.cacheDir, "media-test-$id.sqlite"), "pqcm_media_test_$id")

    private fun openFile(file: File, alias: String): MediaJournal {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val hasKey = store.containsAlias(alias)
        check(file.exists() == hasKey) { "Media journal/key missing; do not reset" }
        val key = if (hasKey) store.getKey(alias, null) as SecretKey else
            KeyGenerator.getInstance("AES", "AndroidKeyStore").apply {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setRandomizedEncryptionRequired(true).build())
            }.generateKey()
        val marker = if (hasKey) ByteArray(0) else Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.ENCRYPT_MODE, key)
            check(iv.size == 12)
            updateAAD(label)
            iv + doFinal(label)
        }
        return MediaJournal.open(file, !hasKey, marker) { box ->
            check(box.size == 12 + label.size + 16)
            val plain = Cipher.getInstance("AES/GCM/NoPadding").run {
                init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, box, 0, 12))
                updateAAD(label)
                doFinal(box, 12, box.size - 12)
            }
            try { check(MessageDigest.isEqual(plain, label)) } finally { plain.fill(0) }
        }
    }
}
