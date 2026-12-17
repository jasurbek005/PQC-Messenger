package com.example.pqcmessenger.crypto

import org.bouncycastle.crypto.generators.Ed25519KeyPairGenerator
import org.bouncycastle.crypto.params.Ed25519KeyGenerationParameters
import org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters
import org.bouncycastle.crypto.params.Ed25519PublicKeyParameters
import org.bouncycastle.crypto.params.ParametersWithContext
import org.bouncycastle.crypto.params.ParametersWithRandom
import org.bouncycastle.crypto.signers.Ed25519Signer
import org.bouncycastle.math.ec.rfc8032.Ed25519
import org.bouncycastle.pqc.crypto.mldsa.MLDSAParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyGenerationParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyPairGenerator
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPublicKeyParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSASigner
import java.security.MessageDigest
import java.security.SecureRandom

/**
 * RFC 10073 composite ML-DSA-65 and Ed25519 signatures.
 *
 * Uses BC lightweight primitives without modifying
 * the Android global security provider registry.
 *
 * Composite component keys must not be reused
 * as standalone signing keys.
 */
class HybridIdentity {

    companion object {

        const val ALGORITHM_OID =
            "1.3.6.1.5.5.7.6.48"

        const val PUBLIC_KEY_SIZE = 1984
        const val PRIVATE_SEED_SIZE = 64
        const val SIGNATURE_SIZE = 3373
        const val MAX_CONTEXT_SIZE = 255

        private const val ML_PUBLIC_SIZE = 1952
        private const val ML_SIGNATURE_SIZE = 3309
        private const val ED_SIGNATURE_SIZE = 64

        private val PREFIX =
            "CompositeAlgorithmSignatures2025"
                .toByteArray(Charsets.US_ASCII)

        private val LABEL =
            "COMPSIG-MLDSA65-Ed25519-SHA512"
                .toByteArray(Charsets.US_ASCII)

        private val PARAMETERS =
            MLDSAParameters.ml_dsa_65
    }

    sealed interface PublicKey

    sealed interface PrivateKey

    private class CompositePublicKey(
        val mlDsa: MLDSAPublicKeyParameters,
        val ed25519: Ed25519PublicKeyParameters
    ) : PublicKey

    private class CompositePrivateKey(
        val mlDsa: MLDSAPrivateKeyParameters,
        val ed25519: Ed25519PrivateKeyParameters
    ) : PrivateKey

    class KeyPair internal constructor(
        val publicKey: PublicKey,
        val privateKey: PrivateKey
    )

    private val random = SecureRandom()

    // Restore only from the authenticated device vault. No private export API.
    internal fun fromDeviceSeed(seed: ByteArray): KeyPair {
        require(seed.size == PRIVATE_SEED_SIZE)
        val mlSeed = seed.copyOfRange(0, 32)
        try {
            val ml = MLDSAPrivateKeyParameters(PARAMETERS, mlSeed)
            val ed = Ed25519PrivateKeyParameters(seed, 32)
            return KeyPair(
                CompositePublicKey(ml.publicKeyParameters, ed.generatePublicKey()),
                CompositePrivateKey(ml, ed)
            )
        } finally {
            mlSeed.fill(0)
        }
    }

    fun generateKeyPair(): KeyPair {

        val mlGenerator = MLDSAKeyPairGenerator()

        mlGenerator.init(
            MLDSAKeyGenerationParameters(
                random,
                PARAMETERS
            )
        )

        val mlPair = mlGenerator.generateKeyPair()

        val edGenerator = Ed25519KeyPairGenerator()

        edGenerator.init(
            Ed25519KeyGenerationParameters(random)
        )

        val edPair = edGenerator.generateKeyPair()

        return KeyPair(
            CompositePublicKey(
                mlPair.public as MLDSAPublicKeyParameters,
                edPair.public as Ed25519PublicKeyParameters
            ),
            CompositePrivateKey(
                mlPair.private as MLDSAPrivateKeyParameters,
                edPair.private as Ed25519PrivateKeyParameters
            )
        )
    }

    fun encodePublicKey(
        publicKey: PublicKey
    ): ByteArray {

        require(publicKey is CompositePublicKey)

        require(
            publicKey.mlDsa.parameters == PARAMETERS
        )

        val ml = publicKey.mlDsa.encoded
        val ed = publicKey.ed25519.encoded

        check(ml.size == ML_PUBLIC_SIZE)
        check(ed.size == 32)

        check(Ed25519.validatePublicKeyFull(ed, 0))

        return ml + ed
    }

    fun decodePublicKey(
        encoded: ByteArray
    ): PublicKey {

        require(encoded.size == PUBLIC_KEY_SIZE) {
            "Invalid composite public key length"
        }

        val ml = encoded.copyOfRange(
            0, ML_PUBLIC_SIZE
        )

        val ed = encoded.copyOfRange(
            ML_PUBLIC_SIZE, PUBLIC_KEY_SIZE
        )

        require(Ed25519.validatePublicKeyFull(ed, 0)) {
            "Invalid composite Ed25519 public key"
        }

        return CompositePublicKey(
            MLDSAPublicKeyParameters(PARAMETERS, ml),
            Ed25519PublicKeyParameters(ed)
        )
    }

    private fun prepareMessage(
        message: ByteArray,
        context: ByteArray
    ): ByteArray {

        require(context.size <= MAX_CONTEXT_SIZE) {
            "Composite context exceeds 255 bytes"
        }

        val hash = MessageDigest
            .getInstance("SHA-512")
            .digest(message)

        return PREFIX +
            LABEL +
            byteArrayOf(context.size.toByte()) +
            context +
            hash
    }

    fun sign(
        privateKey: PrivateKey,
        message: ByteArray,
        context: ByteArray = byteArrayOf()
    ): ByteArray {

        require(context.size <= MAX_CONTEXT_SIZE)

        require(privateKey is CompositePrivateKey)

        require(
            privateKey.mlDsa.parameters == PARAMETERS
        )

        val prepared = prepareMessage(
            message, context
        )

        val mlSigner = MLDSASigner()
        val edSigner = Ed25519Signer()

        return try {

            mlSigner.init(
                true,
                ParametersWithContext(
                    ParametersWithRandom(
                        privateKey.mlDsa,
                        random
                    ),
                    LABEL.copyOf()
                )
            )

            mlSigner.update(
                prepared, 0, prepared.size
            )

            val mlSignature =
                mlSigner.generateSignature()

            edSigner.init(
                true,
                privateKey.ed25519
            )

            edSigner.update(
                prepared, 0, prepared.size
            )

            val edSignature =
                edSigner.generateSignature()

            check(
                mlSignature.size == ML_SIGNATURE_SIZE
            )

            check(
                edSignature.size == ED_SIGNATURE_SIZE
            )

            mlSignature + edSignature

        } finally {

            prepared.fill(0)

            mlSigner.reset()
            edSigner.reset()
        }
    }

    fun verify(
        publicKey: PublicKey,
        message: ByteArray,
        signature: ByteArray,
        context: ByteArray = byteArrayOf()
    ): Boolean {

        if (signature.size != SIGNATURE_SIZE ||
            context.size > MAX_CONTEXT_SIZE
        ) {
            return false
        }

        if (publicKey !is CompositePublicKey) {
            return false
        }

        if (publicKey.mlDsa.parameters != PARAMETERS ||
            publicKey.mlDsa.encoded.size != ML_PUBLIC_SIZE
        ) {
            return false
        }

        val edPublic = publicKey.ed25519.encoded

        if (edPublic.size != 32 ||
            !Ed25519.validatePublicKeyFull(edPublic, 0)
        ) {
            return false
        }

        val mlSignature = signature.copyOfRange(
            0, ML_SIGNATURE_SIZE
        )

        val edSignature = signature.copyOfRange(
            ML_SIGNATURE_SIZE, SIGNATURE_SIZE
        )

        val prepared = prepareMessage(
            message, context
        )

        val mlSigner = MLDSASigner()
        val edSigner = Ed25519Signer()

        return try {

            mlSigner.init(
                false,
                ParametersWithContext(
                    publicKey.mlDsa,
                    LABEL.copyOf()
                )
            )

            mlSigner.update(
                prepared, 0, prepared.size
            )

            val mlValid = mlSigner.verifySignature(
                mlSignature
            )

            edSigner.init(
                false,
                publicKey.ed25519
            )

            edSigner.update(
                prepared, 0, prepared.size
            )

            val edValid = edSigner.verifySignature(
                edSignature
            )

            mlValid && edValid

        } finally {

            prepared.fill(0)

            mlSigner.reset()
            edSigner.reset()
        }
    }
}
