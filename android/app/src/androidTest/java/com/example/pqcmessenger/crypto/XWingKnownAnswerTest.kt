package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.bouncycastle.crypto.prng.FixedSecureRandom
import org.bouncycastle.pqc.crypto.xwing.XWingKEMGenerator
import org.bouncycastle.pqc.crypto.xwing.XWingKeyGenerationParameters
import org.bouncycastle.pqc.crypto.xwing.XWingKeyPairGenerator
import org.bouncycastle.pqc.crypto.xwing.XWingPrivateKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import org.bouncycastle.util.encoders.Hex
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class XWingKnownAnswerTest {

    private val kem = XWingHybridKem()

    private fun vector(index: Int): JSONObject {
        val context = InstrumentationRegistry
            .getInstrumentation().context

        val content = context.assets
            .open("crypto/xwing-kat-vectors.json")
            .bufferedReader()
            .use { it.readText() }

        val root = JSONObject(content)

        assertEquals(
            "draft-connolly-cfrg-xwing-kem-11",
            root.getString("source")
        )

        return root.getJSONArray("vectors")
            .getJSONObject(index)
    }

    private fun value(
        vector: JSONObject,
        name: String
    ): ByteArray {
        return Hex.decode(vector.getString(name))
    }

    private fun verifyKeyGeneration(index: Int) {
        val v = vector(index)
        val seed = value(v, "seed")

        val random = FixedSecureRandom(seed)
        val generator = XWingKeyPairGenerator()

        generator.init(
            XWingKeyGenerationParameters(random)
        )

        val pair = generator.generateKeyPair()

        val publicKey =
            pair.public as XWingPublicKeyParameters

        val privateKey =
            pair.private as XWingPrivateKeyParameters

        assertArrayEquals(
            "Public key mismatch",
            value(v, "pk"),
            kem.encodePublicKey(publicKey)
        )

        assertArrayEquals(
            "Private key seed mismatch",
            value(v, "sk"),
            privateKey.encoded
        )

        assertTrue(
            "Unused key generation seed",
            random.isExhausted
        )
    }

    private fun verifyEncapsulation(index: Int) {
        val v = vector(index)

        val publicKey =
            kem.decodePublicKey(value(v, "pk"))

        val random =
            FixedSecureRandom(value(v, "eseed"))

        val generator = XWingKEMGenerator(random)

        val result =
            generator.generateEncapsulated(publicKey)

        try {
            assertArrayEquals(
                "Ciphertext mismatch",
                value(v, "ct"),
                result.encapsulation
            )

            val secret = result.secret

            try {
                assertArrayEquals(
                    "Shared secret mismatch",
                    value(v, "ss"),
                    secret
                )
            } finally {
                secret.fill(0)
            }

            assertTrue(
                "Unused encapsulation seed",
                random.isExhausted
            )
        } finally {
            result.destroy()
        }
    }

    private fun verifyDecapsulation(index: Int) {
        val v = vector(index)

        val privateKey =
            XWingPrivateKeyParameters(value(v, "sk"))

        val secret = kem.decapsulate(
            privateKey,
            value(v, "ct")
        )

        try {
            assertArrayEquals(
                "Decapsulation shared secret mismatch",
                value(v, "ss"),
                secret
            )
        } finally {
            secret.fill(0)
        }
    }

    @Test
    fun vector1KeyGeneration() {
        verifyKeyGeneration(0)
    }

    @Test
    fun vector1Encapsulation() {
        verifyEncapsulation(0)
    }

    @Test
    fun vector1Decapsulation() {
        verifyDecapsulation(0)
    }

    @Test
    fun vector2KeyGeneration() {
        verifyKeyGeneration(1)
    }

    @Test
    fun vector2Encapsulation() {
        verifyEncapsulation(1)
    }

    @Test
    fun vector2Decapsulation() {
        verifyDecapsulation(1)
    }

    @Test
    fun vector3KeyGeneration() {
        verifyKeyGeneration(2)
    }

    @Test
    fun vector3Encapsulation() {
        verifyEncapsulation(2)
    }

    @Test
    fun vector3Decapsulation() {
        verifyDecapsulation(2)
    }

}
