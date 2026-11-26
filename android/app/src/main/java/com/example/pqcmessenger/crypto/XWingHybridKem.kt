package com.example.pqcmessenger.crypto

import org.bouncycastle.crypto.AsymmetricCipherKeyPair
import org.bouncycastle.pqc.crypto.xwing.XWingKeyGenerationParameters
import org.bouncycastle.pqc.crypto.xwing.XWingKeyPairGenerator
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPrivateKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingKEMGenerator
import org.bouncycastle.pqc.crypto.xwing.XWingKEMExtractor
import java.security.SecureRandom

class XWingHybridKem {

    companion object {
        const val PUBLIC_KEY_SIZE = 1216
        const val CIPHERTEXT_SIZE = 1120
        const val SHARED_SECRET_SIZE = 32
    }

    private val random = SecureRandom()

    data class EncapsulationResult(
        val ciphertext: ByteArray,
        val sharedSecret: ByteArray
    )

    fun generateKeyPair(): AsymmetricCipherKeyPair {

        val generator = XWingKeyPairGenerator()

        generator.init(
            XWingKeyGenerationParameters(random)
        )

        return generator.generateKeyPair()
    }

    fun encodePublicKey(
        publicKey: XWingPublicKeyParameters
    ): ByteArray {

        val encoded = publicKey.encoded

        check(encoded.size == PUBLIC_KEY_SIZE) {
            "Invalid X-Wing public key size"
        }

        return encoded
    }

    fun decodePublicKey(
        encoded: ByteArray
    ): XWingPublicKeyParameters {

        require(encoded.size == PUBLIC_KEY_SIZE) {
            "Invalid X-Wing public key length"
        }

        return XWingPublicKeyParameters(
            encoded.copyOf()
        )
    }

    fun encapsulate(
        publicKey: XWingPublicKeyParameters
    ): EncapsulationResult {

        require(
            publicKey.encoded.size == PUBLIC_KEY_SIZE
        ) {
            "Invalid X-Wing public key length"
        }

        val generator = XWingKEMGenerator(random)

        val result =
            generator.generateEncapsulated(publicKey)

        try {
            val ciphertext = result.encapsulation
            val sharedSecret = result.secret

            try {
                check(
                    ciphertext.size == CIPHERTEXT_SIZE
                )

                check(
                    sharedSecret.size == SHARED_SECRET_SIZE
                )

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
        privateKey: XWingPrivateKeyParameters,
        ciphertext: ByteArray
    ): ByteArray {

        require(ciphertext.size == CIPHERTEXT_SIZE) {
            "Invalid X-Wing ciphertext length"
        }

        val extractor = XWingKEMExtractor(privateKey)

        check(
            extractor.encapsulationLength == CIPHERTEXT_SIZE
        ) {
            "Unexpected X-Wing encapsulation length"
        }

        val sharedSecret =
            extractor.extractSecret(ciphertext)

        if (sharedSecret.size != SHARED_SECRET_SIZE) {
            sharedSecret.fill(0)
            error("Invalid X-Wing shared secret length")
        }

        return sharedSecret
    }
}
