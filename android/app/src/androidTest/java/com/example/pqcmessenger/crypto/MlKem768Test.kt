package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MlKem768Test {

    @Test
    fun encapsulationAndDecapsulationProduceSameSecret() {
        val kem = MlKem768()
        val keyPair = kem.generateKeyPair()

        val publicKey = keyPair.public as MLKEMPublicKeyParameters
        val privateKey = keyPair.private as MLKEMPrivateKeyParameters

        val result = kem.encapsulate(publicKey)
        val recoveredSecret = kem.decapsulate(
            privateKey,
            result.ciphertext
        )

        assertEquals(32, result.sharedSecret.size)
        assertEquals(1088, result.ciphertext.size)
        assertArrayEquals(result.sharedSecret, recoveredSecret)
    }

    @Test
    fun independentEncapsulationsProduceDifferentSecrets() {
        val kem = MlKem768()
        val keyPair = kem.generateKeyPair()
        val publicKey = keyPair.public as MLKEMPublicKeyParameters

        val first = kem.encapsulate(publicKey)
        val second = kem.encapsulate(publicKey)

        assertFalse(first.sharedSecret.contentEquals(second.sharedSecret))
        assertFalse(first.ciphertext.contentEquals(second.ciphertext))
    }
}
