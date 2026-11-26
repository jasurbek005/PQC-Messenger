package com.example.pqcmessenger.crypto

import org.bouncycastle.crypto.params.X25519PrivateKeyParameters
import org.bouncycastle.crypto.params.X25519PublicKeyParameters
import java.security.SecureRandom

class X25519KeyAgreement {

    companion object {
        const val PUBLIC_KEY_SIZE = 32
        const val SHARED_SECRET_SIZE = 32
    }

    private val random = SecureRandom()

    fun generatePrivateKey(): X25519PrivateKeyParameters {
        return X25519PrivateKeyParameters(random)
    }

    fun getPublicKey(
        privateKey: X25519PrivateKeyParameters
    ): ByteArray {
        return privateKey.generatePublicKey().encoded
    }

    fun deriveSharedSecret(
        privateKey: X25519PrivateKeyParameters,
        peerPublicKey: ByteArray
    ): ByteArray {

        require(peerPublicKey.size == PUBLIC_KEY_SIZE) {
            "Invalid X25519 public key length"
        }

        val publicKey = X25519PublicKeyParameters(
            peerPublicKey,
            0
        )

        val sharedSecret = ByteArray(SHARED_SECRET_SIZE)

        try {
            privateKey.generateSecret(
                publicKey,
                sharedSecret,
                0
            )

            var accumulator = 0

            for (value in sharedSecret) {
                accumulator =
                    accumulator or (value.toInt() and 0xFF)
            }

            require(accumulator != 0) {
                "Invalid all-zero X25519 shared secret"
            }

            return sharedSecret

        } catch (e: Exception) {
            sharedSecret.fill(0)
            throw e
        }
    }
}
