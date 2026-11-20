package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class LocalEncryptionTest {

    @Test
    fun encryptAndDecrypt() {
        val encryption = LocalEncryption()
        val original = "Salom PQC Messenger".toByteArray(Charsets.UTF_8)

        val encrypted = encryption.encrypt(original)
        val decrypted = encryption.decrypt(encrypted)

        assertFalse(original.contentEquals(encrypted))
        assertArrayEquals(original, decrypted)
    }

    @Test
    fun encryptionUsesFreshIv() {
        val encryption = LocalEncryption()
        val message = "Test xabari".toByteArray(Charsets.UTF_8)

        val first = encryption.encrypt(message)
        val second = encryption.encrypt(message)

        assertFalse(first.contentEquals(second))
    }

    @Test
    fun modifiedCiphertextIsRejected() {
        val encryption = LocalEncryption()
        val encrypted = encryption.encrypt(
            "Maxfiy xabar".toByteArray(Charsets.UTF_8)
        )

        encrypted[encrypted.lastIndex] =
            (encrypted.last().toInt() xor 1).toByte()

        assertThrows(Exception::class.java) {
            encryption.decrypt(encrypted)
        }
    }
}
