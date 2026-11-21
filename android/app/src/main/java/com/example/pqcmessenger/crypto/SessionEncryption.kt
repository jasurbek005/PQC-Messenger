package com.example.pqcmessenger.crypto

import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

class SessionEncryption {

    companion object {
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val IV_SIZE = 12
        private const val TAG_BITS = 128
        private const val KEY_SIZE = 32
        private val INFO = "PQC-Messenger-Session-v1".toByteArray(
            Charsets.UTF_8
        )
    }

    private val random = SecureRandom()

    fun deriveSessionKey(
        sharedSecret: ByteArray,
        salt: ByteArray
    ): ByteArray {
        require(sharedSecret.size == KEY_SIZE) {
            "Expected 32-byte ML-KEM shared secret"
        }
        require(salt.size == KEY_SIZE) {
            "Expected 32-byte session salt"
        }

        return HkdfSha256.deriveKey(
            sharedSecret,
            salt,
            INFO,
            KEY_SIZE
        )
    }

    fun encrypt(
        sessionKey: ByteArray,
        plaintext: ByteArray,
        aad: ByteArray = ByteArray(0)
    ): ByteArray {
        require(sessionKey.size == KEY_SIZE)

        val iv = ByteArray(IV_SIZE)
        random.nextBytes(iv)

        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(
            Cipher.ENCRYPT_MODE,
            SecretKeySpec(sessionKey, "AES"),
            GCMParameterSpec(TAG_BITS, iv)
        )

        cipher.updateAAD(aad)

        return iv + cipher.doFinal(plaintext)
    }

    fun decrypt(
        sessionKey: ByteArray,
        encrypted: ByteArray,
        aad: ByteArray = ByteArray(0)
    ): ByteArray {
        require(sessionKey.size == KEY_SIZE)
        require(encrypted.size >= IV_SIZE + TAG_BITS / 8)

        val iv = encrypted.copyOfRange(0, IV_SIZE)
        val ciphertext = encrypted.copyOfRange(
            IV_SIZE,
            encrypted.size
        )

        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(
            Cipher.DECRYPT_MODE,
            SecretKeySpec(sessionKey, "AES"),
            GCMParameterSpec(TAG_BITS, iv)
        )

        cipher.updateAAD(aad)

        return cipher.doFinal(ciphertext)
    }
}
