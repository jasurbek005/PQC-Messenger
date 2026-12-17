package com.example.pqcmessenger.crypto

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

internal object AndroidIdentityVault {
    private const val ALIAS = "pqcm_identity_v1"

    fun open(context: Context): IdentityVault = openWithAlias(context, ALIAS)

    internal fun openWithAlias(context: Context, alias: String): IdentityVault {
        require(alias == ALIAS || alias.matches(Regex("pqcm_test_[0-9a-f-]{36}")))
        return IdentityVault(File(context.applicationContext.noBackupFilesDir, alias)) { create ->
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            if (create) {
                check(!store.containsAlias(alias))
                val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
                generator.init(KeyGenParameterSpec.Builder(alias,
                    KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setKeySize(256)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setRandomizedEncryptionRequired(true).build())
                generator.generateKey()
            } else {
                checkNotNull(store.getKey(alias, null) as? SecretKey)
            }
        }
    }
}
