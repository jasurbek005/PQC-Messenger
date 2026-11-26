package com.example.pqcmessenger.crypto

import org.bouncycastle.crypto.AsymmetricCipherKeyPair
import org.bouncycastle.crypto.params.ParametersWithRandom
import org.bouncycastle.pqc.crypto.mldsa.MLDSAParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyGenerationParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyPairGenerator
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPublicKeyParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSASigner
import java.security.SecureRandom

class MlDsa65Identity {

    companion object {
        const val PUBLIC_KEY_SIZE = 1952
        const val PRIVATE_SEED_SIZE = 32
        const val EXPANDED_PRIVATE_KEY_SIZE = 4032
        const val SIGNATURE_SIZE = 3309
    }

    private val random = SecureRandom()

    private val parameters = MLDSAParameters.ml_dsa_65

    fun generateKeyPair(): AsymmetricCipherKeyPair {
        val generator = MLDSAKeyPairGenerator()

        generator.init(
            MLDSAKeyGenerationParameters(
                random,
                parameters
            )
        )

        return generator.generateKeyPair()
    }

    fun encodePublicKey(
        publicKey: MLDSAPublicKeyParameters
    ): ByteArray {

        require(publicKey.parameters == parameters) {
            "Expected ML-DSA-65 public key"
        }

        val encoded = publicKey.encoded

        check(encoded.size == PUBLIC_KEY_SIZE) {
            "Invalid ML-DSA-65 public key size"
        }

        return encoded
    }

    fun decodePublicKey(
        encoded: ByteArray
    ): MLDSAPublicKeyParameters {

        require(encoded.size == PUBLIC_KEY_SIZE) {
            "Invalid ML-DSA-65 public key length"
        }

        return MLDSAPublicKeyParameters(
            parameters,
            encoded.copyOf()
        )
    }

    fun sign(
        privateKey: MLDSAPrivateKeyParameters,
        message: ByteArray
    ): ByteArray {

        require(privateKey.parameters == parameters) {
            "Expected ML-DSA-65 private key"
        }

        val signer = MLDSASigner()

        signer.init(
            true,
            ParametersWithRandom(
                privateKey,
                random
            )
        )

        return try {

            signer.update(message, 0, message.size)

            val signature = signer.generateSignature()

            check(signature.size == SIGNATURE_SIZE) {
                "Invalid ML-DSA-65 signature size"
            }

            signature

        } finally {
            signer.reset()
        }
    }

    fun verify(
        publicKey: MLDSAPublicKeyParameters,
        message: ByteArray,
        signature: ByteArray
    ): Boolean {

        if (publicKey.parameters != parameters) {
            return false
        }

        if (publicKey.encoded.size != PUBLIC_KEY_SIZE) {
            return false
        }

        if (signature.size != SIGNATURE_SIZE) {
            return false
        }

        val signer = MLDSASigner()

        signer.init(false, publicKey)

        return try {

            signer.update(message, 0, message.size)

            signer.verifySignature(signature)

        } finally {
            signer.reset()
        }
    }
}
