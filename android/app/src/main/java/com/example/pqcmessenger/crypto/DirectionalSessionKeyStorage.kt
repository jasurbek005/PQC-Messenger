package com.example.pqcmessenger.crypto

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import java.io.File
import java.nio.ByteBuffer
import java.security.KeyStore
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class DirectionalSessionKeyStorage private constructor(context: Context, pqcm: Boolean) {
    constructor(context: Context) : this(context, false)

    private val alias = if (pqcm) "pqcm_traffic_v1" else ALIAS

    companion object {
        internal fun forPqcm(context: Context) = DirectionalSessionKeyStorage(context, true)
        private const val ALIAS = "pqc_directional_storage_v1"
        private const val KEYSTORE = "AndroidKeyStore"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"

        private const val VERSION: Byte = 1
        private const val INITIATOR: Byte = 1
        private const val RESPONDER: Byte = 2

        private const val KEY_SIZE = 32
        private const val IV_SIZE = 12
        private const val TAG_BITS = 128
        private const val RECORD_SIZE = 66
        private const val FILE_SIZE = 94

        private val storageLock = Any()

        private val DOMAIN =
            "PQC-Messenger-DirectionalStorage-v1"
                .toByteArray(Charsets.UTF_8)
    }

    private val directory = File(
        context.applicationContext.noBackupFilesDir,
        if (pqcm) "pqcm_traffic_v1" else "directional_session_keys"
    ).apply {
        check(isDirectory || mkdirs() || isDirectory)
    }

    private fun getKey(create: Boolean): SecretKey {
        val store = KeyStore.getInstance(KEYSTORE).apply {
            load(null)
        }

        val existing = store.getKey(alias, null)

        if (existing != null) {
            return existing as SecretKey
        }

        check(create) {
            "Directional storage key is missing"
        }

        val generator = KeyGenerator.getInstance(
            KeyProperties.KEY_ALGORITHM_AES,
            KEYSTORE
        )

        generator.init(
            KeyGenParameterSpec.Builder(
                alias,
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

    private fun exists(file: File): Boolean {
        return file.exists() ||
            File(file.path + ".bak").exists() ||
            File(file.path + ".new").exists()
    }

    private fun buildAad(sessionId: String): ByteArray {
        val id = sessionId.toByteArray(Charsets.UTF_8)

        return ByteBuffer.allocate(
            4 + DOMAIN.size + 4 + id.size
        )
            .putInt(DOMAIN.size)
            .put(DOMAIN)
            .putInt(id.size)
            .put(id)
            .array()
    }

    fun save(
        keys: DirectionalSessionKeyManager.DirectionalKeys
    ) = synchronized(storageLock) {

        require(keys.sessionId.isNotBlank())
        require(keys.sendKey.size == KEY_SIZE)
        require(keys.receiveKey.size == KEY_SIZE)

        require(!keys.sendKey.contentEquals(keys.receiveKey)) {
            "Directional keys must be different"
        }

        val file = fileFor(keys.sessionId)

        check(!exists(file)) {
            "Directional session already exists"
        }

        val role = when (keys.role) {
            DirectionalSessionKeyManager.Role.INITIATOR ->
                INITIATOR
            DirectionalSessionKeyManager.Role.RESPONDER ->
                RESPONDER
        }

        val record = ByteBuffer.allocate(RECORD_SIZE)
            .put(VERSION)
            .put(role)
            .put(keys.sendKey)
            .put(keys.receiveKey)
            .array()

        try {
            val cipher = Cipher.getInstance(TRANSFORMATION)

            cipher.init(
                Cipher.ENCRYPT_MODE,
                getKey(create = true)
            )

            cipher.updateAAD(buildAad(keys.sessionId))

            check(cipher.iv.size == IV_SIZE)

            val encrypted = cipher.iv + cipher.doFinal(record)

            check(encrypted.size == FILE_SIZE)

            val atomicFile = AtomicFile(file)
            val stream = atomicFile.startWrite()

            try {
                stream.write(encrypted)
                atomicFile.finishWrite(stream)
            } catch (e: Exception) {
                atomicFile.failWrite(stream)
                throw e
            }
        } finally {
            record.fill(0)
        }
    }

    fun load(
        sessionId: String
    ): DirectionalSessionKeyManager.DirectionalKeys? =
        synchronized(storageLock) {

            val file = fileFor(sessionId)

            if (!exists(file)) {
                return@synchronized null
            }

            val encrypted = AtomicFile(file).openRead().use {
                val bytes = ByteArray(FILE_SIZE)
                java.io.DataInputStream(it).apply {
                    readFully(bytes)
                    require(read() == -1) {
                        "Invalid encrypted record size"
                    }
                }
                bytes
            }

            val cipher = Cipher.getInstance(TRANSFORMATION)

            cipher.init(
                Cipher.DECRYPT_MODE,
                getKey(create = false),
                GCMParameterSpec(
                    TAG_BITS,
                    encrypted.copyOfRange(0, IV_SIZE)
                )
            )

            cipher.updateAAD(buildAad(sessionId))

            val record = cipher.doFinal(
                encrypted.copyOfRange(IV_SIZE, FILE_SIZE)
            )

            try {
                require(record.size == RECORD_SIZE)

                val buffer = ByteBuffer.wrap(record)

                require(buffer.get() == VERSION) {
                    "Unsupported storage version"
                }

                val role = when (buffer.get()) {
                    INITIATOR ->
                        DirectionalSessionKeyManager.Role.INITIATOR
                    RESPONDER ->
                        DirectionalSessionKeyManager.Role.RESPONDER
                    else -> error("Invalid session role")
                }

                val sendKey = ByteArray(KEY_SIZE)
                val receiveKey = ByteArray(KEY_SIZE)

                buffer.get(sendKey)
                buffer.get(receiveKey)

                require(!sendKey.contentEquals(receiveKey))

                DirectionalSessionKeyManager.DirectionalKeys(
                    sessionId = sessionId,
                    role = role,
                    sendKey = sendKey,
                    receiveKey = receiveKey
                )
            } finally {
                record.fill(0)
            }
        }

    fun delete(sessionId: String): Boolean =
        synchronized(storageLock) {

            val file = fileFor(sessionId)

            AtomicFile(file).delete()

            !exists(file)
        }
}
