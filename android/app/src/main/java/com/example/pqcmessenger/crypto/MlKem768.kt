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
        val generator = MLKEMGenerator(random)
        val secretWithEncapsulation = generator.generateEncapsulated(publicKey)

        return try {
            EncapsulationResult(
                ciphertext = secretWithEncapsulation.encapsulation,
                sharedSecret = secretWithEncapsulation.secret
            )
        } finally {
            secretWithEncapsulation.destroy()
        }
    }

    fun decapsulate(
        privateKey: MLKEMPrivateKeyParameters,
        ciphertext: ByteArray
    ): ByteArray {
        val extractor = MLKEMExtractor(privateKey)
        return extractor.extractSecret(ciphertext)
    }
}
