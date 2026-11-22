package com.example.pqcmessenger.crypto

import android.content.Context
import android.util.AtomicFile
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import java.security.MessageDigest
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class SessionKeyStorage(context: Context) {

    companion object {
        private const val ALIAS = "pqc_session_storage_v1"
        private const val KEYSTORE = "AndroidKeyStore"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val IV_SIZE = 12
        private const val TAG_BITS = 128
        private const val KEY_SIZE = 32
    }

    private val directory = File(
        context.applicationContext.filesDir,
        "session_keys"
    ).apply {
        check(isDirectory || mkdirs())
    }

    private fun getOrCreateKey(): SecretKey {
        val store = KeyStore.getInstance(KEYSTORE).apply {
            load(null)
        }

        val existing = store.getKey(ALIAS, null)
        if (existing != null) return existing as SecretKey

        val generator = KeyGenerator.getInstance(
            KeyProperties.KEY_ALGORITHM_AES,
            KEYSTORE
        )

        generator.init(
            KeyGenParameterSpec.Builder(
                ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or
                    KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(
                    KeyProperties.ENCRYPTION_PADDING_NONE
                )
                .setKeySize(256)
                .setRandomizedEncryptionRequired(true)
                .build()
        )

        return generator.generateKey()
    }

    private fun fileFor(sessionId: String): File {
        require(sessionId.isNotBlank())

        val digest = MessageDigest.getInstance("SHA-256")
            .digest(sessionId.toByteArray(Charsets.UTF_8))

        val name = digest.joinToString("") {
            "%02x".format(it.toInt() and 0xff)
        }

        return File(directory, "$name.key")
    }

    fun save(sessionId: String, key: ByteArray) {
        require(key.size == KEY_SIZE)

        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        cipher.updateAAD(sessionId.toByteArray(Charsets.UTF_8))

        val encrypted = cipher.iv + cipher.doFinal(key)

        val atomicFile = AtomicFile(fileFor(sessionId))
        val stream = atomicFile.startWrite()

        try {
            stream.write(encrypted)
            atomicFile.finishWrite(stream)
        } catch (e: Exception) {
            atomicFile.failWrite(stream)
            throw e
        }
    }

    fun load(sessionId: String): ByteArray? {
        val file = fileFor(sessionId)
        val atomicFile = AtomicFile(file)

        if (!file.exists() &&
            !File(file.path + ".bak").exists()) {
            return null
        }

        val encrypted = atomicFile.openRead().use {
            it.readBytes()
        }
        require(encrypted.size >= IV_SIZE + TAG_BITS / 8)

        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(
            Cipher.DECRYPT_MODE,
            getOrCreateKey(),
            GCMParameterSpec(
                TAG_BITS,
                encrypted.copyOfRange(0, IV_SIZE)
            )
        )

        cipher.updateAAD(sessionId.toByteArray(Charsets.UTF_8))

        return cipher.doFinal(
            encrypted.copyOfRange(IV_SIZE, encrypted.size)
        )
    }

    fun delete(sessionId: String): Boolean {
        val file = fileFor(sessionId)
        val atomicFile = AtomicFile(file)

        atomicFile.delete()

        return !file.exists() &&
            !File(file.path + ".bak").exists()
    }
}
