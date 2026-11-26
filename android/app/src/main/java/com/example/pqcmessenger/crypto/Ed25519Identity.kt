package com.example.pqcmessenger.crypto

import org.bouncycastle.crypto.AsymmetricCipherKeyPair
import org.bouncycastle.crypto.generators.Ed25519KeyPairGenerator
import org.bouncycastle.crypto.params.Ed25519KeyGenerationParameters
import org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters
import org.bouncycastle.crypto.params.Ed25519PublicKeyParameters
import org.bouncycastle.crypto.signers.Ed25519Signer
import org.bouncycastle.math.ec.rfc8032.Ed25519
import java.security.SecureRandom

class Ed25519Identity {

    companion object {
        const val PUBLIC_KEY_SIZE = 32
        const val PRIVATE_SEED_SIZE = 32
        const val SIGNATURE_SIZE = 64
    }

    private val random = SecureRandom()

    fun generateKeyPair(): AsymmetricCipherKeyPair {
        val generator = Ed25519KeyPairGenerator()

        generator.init(
            Ed25519KeyGenerationParameters(random)
        )

        return generator.generateKeyPair()
    }

    fun encodePublicKey(
        publicKey: Ed25519PublicKeyParameters
    ): ByteArray {
        val encoded = publicKey.encoded

        check(encoded.size == PUBLIC_KEY_SIZE)

        return encoded
    }

    fun decodePublicKey(
        encoded: ByteArray
    ): Ed25519PublicKeyParameters {

        require(encoded.size == PUBLIC_KEY_SIZE) {
            "Invalid Ed25519 public key length"
        }

        val copy = encoded.copyOf()

        require(Ed25519.validatePublicKeyFull(copy, 0)) {
            "Invalid Ed25519 public key"
        }

        return Ed25519PublicKeyParameters(copy)
    }

    fun sign(
        privateKey: Ed25519PrivateKeyParameters,
        message: ByteArray
    ): ByteArray {

        val signer = Ed25519Signer()

        signer.init(true, privateKey)

        return try {
            signer.update(message, 0, message.size)

            val signature = signer.generateSignature()

            check(signature.size == SIGNATURE_SIZE)

            signature
        } finally {
            signer.reset()
        }
    }

    fun verify(
        publicKey: Ed25519PublicKeyParameters,
        message: ByteArray,
        signature: ByteArray
    ): Boolean {

        if (signature.size != SIGNATURE_SIZE) {
            return false
        }

        val encoded = publicKey.encoded

        if (encoded.size != PUBLIC_KEY_SIZE ||
            !Ed25519.validatePublicKeyFull(encoded, 0)
        ) {
            return false
        }

        val signer = Ed25519Signer()

        signer.init(false, publicKey)

        return try {
            signer.update(message, 0, message.size)

            signer.verifySignature(signature)
        } finally {
            signer.reset()
        }
    }
}
