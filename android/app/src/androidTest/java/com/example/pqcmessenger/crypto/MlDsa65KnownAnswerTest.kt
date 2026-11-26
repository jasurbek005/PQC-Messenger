package com.example.pqcmessenger.crypto

import androidx.test.platform.app.InstrumentationRegistry
import org.bouncycastle.crypto.CipherParameters
import org.bouncycastle.crypto.params.ParametersWithContext
import org.bouncycastle.crypto.params.ParametersWithRandom
import org.bouncycastle.crypto.prng.FixedSecureRandom
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyGenerationParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAKeyPairGenerator
import org.bouncycastle.pqc.crypto.mldsa.MLDSAParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPrivateKeyParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSAPublicKeyParameters
import org.bouncycastle.pqc.crypto.mldsa.MLDSASigner
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.Parameterized

@RunWith(Parameterized::class)
class MlDsa65KnownAnswerTest(
    private val label: String,
    private val mode: String,
    private val deterministic: Boolean,
    private val vector: JSONObject
) {
    companion object {
        private val parameters = MLDSAParameters.ml_dsa_65

        @JvmStatic
        @Parameterized.Parameters(name = "{0}")
        fun vectors(): Collection<Array<Any>> {
            val context = InstrumentationRegistry
                .getInstrumentation().context

            val json = context.assets
                .open("crypto/mldsa65-kat-vectors.json")
                .bufferedReader()
                .use { JSONObject(it.readText()) }

            require(json.getString("algorithm") == "ML-DSA-65")

            val groups = json.getJSONArray("groups")
            val result = mutableListOf<Array<Any>>()

            for (i in 0 until groups.length()) {
                val group = groups.getJSONObject(i)
                val mode = group.getString("mode")
                val gid = group.getInt("tgId")
                val deterministic =
                    group.optBoolean("deterministic", false)

                val tests = group.getJSONArray("tests")

                for (j in 0 until tests.length()) {
                    val test = tests.getJSONObject(j)
                    val tid = test.getInt("tcId")

                    result.add(
                        arrayOf<Any>(
                            "$mode-tg$gid-tc$tid",
                            mode,
                            deterministic,
                            test
                        )
                    )
                }
            }

            require(result.size == 70)
            require(result.map { it[0] }.toSet().size == 70)

            return result
        }
    }

    private fun hex(field: String): ByteArray {
        val value = vector.getString(field)
        require(value.length % 2 == 0)

        return ByteArray(value.length / 2) { i ->
            value.substring(i * 2, i * 2 + 2)
                .toInt(16).toByte()
        }
    }

    @Test
    fun matchesNistVector() {
        when (mode) {
            "keyGen" -> testKeyGeneration()
            "sigGen" -> testSignatureGeneration()
            "sigVer" -> testSignatureVerification()
            else -> error("Unknown mode: $mode")
        }
    }

    private fun testKeyGeneration() {
        val seed = hex("seed")
        val expectedPublic = hex("pk")
        val expectedPrivate = hex("sk")

        try {
            val random = FixedSecureRandom(seed)

            val generator = MLDSAKeyPairGenerator()

            generator.init(
                MLDSAKeyGenerationParameters(
                    random,
                    parameters
                )
            )

            val pair = generator.generateKeyPair()

            val publicKey =
                pair.public as MLDSAPublicKeyParameters

            val privateKey =
                pair.private as MLDSAPrivateKeyParameters

            val actualPrivate = privateKey.encoded

            try {
                assertArrayEquals(
                    "$label public key",
                    expectedPublic,
                    publicKey.encoded
                )

                assertArrayEquals(
                    "$label private key",
                    expectedPrivate,
                    actualPrivate
                )

                assertTrue(
                    "$label randomness consumption",
                    random.isExhausted
                )
            } finally {
                actualPrivate.fill(0)
            }
        } finally {
            seed.fill(0)
            expectedPrivate.fill(0)
        }
    }

    private fun testSignatureGeneration() {
        val encodedPrivate = hex("sk")
        val expectedPublic = hex("pk")
        val message = hex("message")
        val context = hex("context")
        val expectedSignature = hex("signature")

        val rnd = if (deterministic) null else hex("rnd")

        val signer = MLDSASigner()

        try {
            val privateKey = MLDSAPrivateKeyParameters(
                parameters,
                encodedPrivate
            )

            assertArrayEquals(
                "$label imported public key",
                expectedPublic,
                privateKey.publicKeyParameters.encoded
            )

            val random = rnd?.let { FixedSecureRandom(it) }

            val signingParameters: CipherParameters =
                if (random == null) {
                    privateKey
                } else {
                    ParametersWithRandom(privateKey, random)
                }

            signer.init(
                true,
                ParametersWithContext(
                    signingParameters,
                    context
                )
            )

            signer.update(message, 0, message.size)

            val actualSignature = signer.generateSignature()

            assertArrayEquals(
                "$label signature",
                expectedSignature,
                actualSignature
            )

            if (random != null) {
                assertTrue(
                    "$label randomness consumption",
                    random.isExhausted
                )
            }

            val publicKey = MLDSAPublicKeyParameters(
                parameters,
                expectedPublic
            )

            assertTrue(
                "$label generated signature verification",
                verify(publicKey, message, context, actualSignature)
            )
        } finally {
            signer.reset()
            encodedPrivate.fill(0)
            rnd?.fill(0)
        }
    }

    private fun testSignatureVerification() {
        val publicKey = MLDSAPublicKeyParameters(
            parameters,
            hex("pk")
        )

        val actual = verify(
            publicKey,
            hex("message"),
            hex("context"),
            hex("signature")
        )

        assertEquals(
            "$label verification result",
            vector.getBoolean("testPassed"),
            actual
        )
    }

    private fun verify(
        publicKey: MLDSAPublicKeyParameters,
        message: ByteArray,
        context: ByteArray,
        signature: ByteArray
    ): Boolean {
        val verifier = MLDSASigner()

        verifier.init(
            false,
            ParametersWithContext(publicKey, context)
        )

        return try {
            verifier.update(message, 0, message.size)
            verifier.verifySignature(signature)
        } finally {
            verifier.reset()
        }
    }
}
