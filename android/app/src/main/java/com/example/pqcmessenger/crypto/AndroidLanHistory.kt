package com.example.pqcmessenger.crypto

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

internal object AndroidLanHistory {
    private const val ALIAS = "pqcm_history_v1"

    fun forget(context: Context, id: java.util.UUID) =
        LanHistory.forget(File(context.applicationContext.noBackupFilesDir, ALIAS), id)

    fun open(context: Context, pin: IdentityVault.Pin): LanHistory =
        create(context, pin, ALIAS, AndroidIdentityVault.open(context))

    internal fun isolated(context: Context, pin: IdentityVault.Pin, id: java.util.UUID) =
        create(context, pin, "pqcm_history_test_$id",
            AndroidIdentityVault.openWithAlias(context, "pqcm_test_$id"))

    private fun create(
        context: Context, pin: IdentityVault.Pin, alias: String, vault: IdentityVault
    ): LanHistory {
        val app = context.applicationContext
        val directory = File(app.noBackupFilesDir, alias)
        return LanHistory(directory, vault, pin) { create ->
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            if (store.containsAlias(alias)) {
                checkNotNull(store.getKey(alias, null) as? SecretKey)
            } else {
                check(create && checkNotNull(directory.list()).none { it.endsWith(".gcm") })
                val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
                generator.init(KeyGenParameterSpec.Builder(alias,
                    KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setRandomizedEncryptionRequired(true)
                    .setKeySize(256).build())
                generator.generateKey()
            }
        }
    }
}
