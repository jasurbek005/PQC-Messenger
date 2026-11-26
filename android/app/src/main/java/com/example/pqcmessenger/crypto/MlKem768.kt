package com.example.pqcmessenger.crypto

import org.bouncycastle.crypto.AsymmetricCipherKeyPair
import org.bouncycastle.pqc.crypto.mlkem.MLKEMGenerator
import org.bouncycastle.pqc.crypto.mlkem.MLKEMKeyGenerationParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMKeyPairGenerator
import org.bouncycastle.pqc.crypto.mlkem.MLKEMParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMExtractor
import java.security.SecureRandom

class MlKem768 {

    companion object {
        const val PUBLIC_KEY_SIZE = 1184
        const val CIPHERTEXT_SIZE = 1088
        const val SHARED_SECRET_SIZE = 32
    }

    private val random = SecureRandom()

    data class EncapsulationResult(
        val ciphertext: ByteArray,
        val sharedSecret: ByteArray
    )

    fun generateKeyPair(): AsymmetricCipherKeyPair {
        val generator = MLKEMKeyPairGenerator()

        generator.init(
            MLKEMKeyGenerationParameters(
                random,
                MLKEMParameters.ml_kem_768
            )
        )

        return generator.generateKeyPair()
    }

    fun encapsulate(
        publicKey: MLKEMPublicKeyParameters
    ): EncapsulationResult {

        require(
            publicKey.parameters == MLKEMParameters.ml_kem_768
        ) {
            "Invalid ML-KEM public key parameters"
        }

        require(publicKey.encoded.size == PUBLIC_KEY_SIZE) {
            "Invalid ML-KEM-768 public key length"
        }

        val generator = MLKEMGenerator(random)
        val result = generator.generateEncapsulated(publicKey)

        try {
            val ciphertext = result.encapsulation
            val sharedSecret = result.secret

            try {
                check(ciphertext.size == CIPHERTEXT_SIZE)
                check(sharedSecret.size == SHARED_SECRET_SIZE)

                return EncapsulationResult(
                    ciphertext = ciphertext,
                    sharedSecret = sharedSecret
                )
            } catch (e: Exception) {
                sharedSecret.fill(0)
                throw e
            }
        } finally {
            result.destroy()
        }
    }

    fun decapsulate(
        privateKey: MLKEMPrivateKeyParameters,
        ciphertext: ByteArray
    ): ByteArray {

        require(
            privateKey.parameters == MLKEMParameters.ml_kem_768
        ) {
            "Invalid ML-KEM private key parameters"
        }

        require(ciphertext.size == CIPHERTEXT_SIZE) {
            "Invalid ML-KEM-768 ciphertext length"
        }

        val extractor = MLKEMExtractor(privateKey)
        val sharedSecret = extractor.extractSecret(ciphertext)

        if (sharedSecret.size != SHARED_SECRET_SIZE) {
            sharedSecret.fill(0)
            error("Invalid ML-KEM-768 shared secret length")
        }

        return sharedSecret
    }
}
