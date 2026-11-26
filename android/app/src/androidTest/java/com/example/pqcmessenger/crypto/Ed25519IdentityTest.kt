package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters
import org.bouncycastle.crypto.params.Ed25519PublicKeyParameters
import org.bouncycastle.util.encoders.Hex
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class Ed25519IdentityTest {

    private val identity = Ed25519Identity()

    private val message =
        "PQC Messenger Identity Test".toByteArray()

    private fun generatePrivateKey(): Ed25519PrivateKeyParameters {
        return identity.generateKeyPair().private
            as Ed25519PrivateKeyParameters
    }

    private fun assertRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid public key was accepted")
        } catch (_: IllegalArgumentException) {
        }
    }

    @Test
    fun publicKeyHasCorrectSize() {
        val key = generatePrivateKey().generatePublicKey()

        assertEquals(32, identity.encodePublicKey(key).size)
    }

    @Test
    fun signatureHasCorrectSize() {
        val key = generatePrivateKey()

        assertEquals(64, identity.sign(key, message).size)
    }

    @Test
    fun validSignatureIsAccepted() {
        val key = generatePrivateKey()
        val signature = identity.sign(key, message)

        assertTrue(
            identity.verify(
                key.generatePublicKey(),
                message,
                signature
            )
        )
    }

    @Test
    fun emptyMessageCanBeSigned() {
        val key = generatePrivateKey()
        val empty = ByteArray(0)
        val signature = identity.sign(key, empty)

        assertTrue(
            identity.verify(
                key.generatePublicKey(),
                empty,
                signature
            )
        )
    }

    @Test
    fun modifiedMessageIsRejected() {
        val key = generatePrivateKey()
        val signature = identity.sign(key, message)

        val modified = message.copyOf()
        modified[0] = (modified[0].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                key.generatePublicKey(),
                modified,
                signature
            )
        )
    }

    @Test
    fun modifiedSignatureIsRejected() {
        val key = generatePrivateKey()
        val signature = identity.sign(key, message)

        signature[0] = (signature[0].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                key.generatePublicKey(),
                message,
                signature
            )
        )
    }

    @Test
    fun wrongPublicKeyIsRejected() {
        val sender = generatePrivateKey()
        val other = generatePrivateKey()

        val signature = identity.sign(sender, message)

        assertFalse(
            identity.verify(
                other.generatePublicKey(),
                message,
                signature
            )
        )
    }

    @Test
    fun publicKeySerializationRoundTrip() {
        val key = generatePrivateKey()
        val encoded = identity.encodePublicKey(
            key.generatePublicKey()
        )

        val decoded = identity.decodePublicKey(encoded)

        assertArrayEquals(
            encoded,
            identity.encodePublicKey(decoded)
        )

        assertTrue(
            identity.verify(
                decoded,
                message,
                identity.sign(key, message)
            )
        )
    }

    @Test
    fun invalidPublicKeyLengthsAreRejected() {
        for (size in listOf(0, 1, 16, 31, 33, 64, 1024)) {
            assertRejected {
                identity.decodePublicKey(ByteArray(size))
            }
        }
    }

    @Test
    fun invalidSignatureLengthsAreRejected() {
        val publicKey = generatePrivateKey().generatePublicKey()

        for (size in listOf(0, 1, 32, 63, 65, 128, 1024)) {
            assertFalse(
                identity.verify(
                    publicKey,
                    message,
                    ByteArray(size)
                )
            )
        }
    }

    @Test
    fun allZeroPublicKeyIsRejected() {
        val encoded = ByteArray(32)

        assertRejected {
            identity.decodePublicKey(encoded)
        }

        assertRejected {
            Ed25519PublicKeyParameters(encoded)
        }
    }

    @Test
    fun smallOrderPublicKeyIsRejected() {
        val encoded = ByteArray(32)
        encoded[0] = 1

        assertRejected {
            identity.decodePublicKey(encoded)
        }

        assertRejected {
            Ed25519PublicKeyParameters(encoded)
        }
    }

    @Test
    fun nonCanonicalPublicKeyIsRejected() {
        val encoded = Hex.decode(
            "ed" + "ff".repeat(30) + "7f"
        )

        assertRejected {
            identity.decodePublicKey(encoded)
        }

        assertRejected {
            Ed25519PublicKeyParameters(encoded)
        }
    }

    @Test
    fun hundredIndependentKeyPairsAreUnique() {
        val keys = mutableSetOf<String>()

        repeat(100) {
            val key = generatePrivateKey().generatePublicKey()
            val encoded = identity.encodePublicKey(key)

            assertTrue(keys.add(Hex.toHexString(encoded)))
        }

        assertEquals(100, keys.size)
    }

    private fun verifyKnownAnswer(
        seedHex: String,
        publicHex: String,
        messageHex: String,
        signatureHex: String
    ) {
        val seed = Hex.decode(seedHex)
        val expectedPublic = Hex.decode(publicHex)
        val expectedSignature = Hex.decode(signatureHex)
        val input = Hex.decode(messageHex)

        try {
            val privateKey = Ed25519PrivateKeyParameters(seed)
            val publicKey = privateKey.generatePublicKey()

            assertArrayEquals(
                expectedPublic,
                identity.encodePublicKey(publicKey)
            )

            assertArrayEquals(
                expectedSignature,
                identity.sign(privateKey, input)
            )

            assertTrue(
                identity.verify(
                    identity.decodePublicKey(expectedPublic),
                    input,
                    expectedSignature
                )
            )
        } finally {
            seed.fill(0)
        }
    }

    @Test
    fun rfc8032TestVector1() {
        verifyKnownAnswer(
            "9d61b19deffd5a60ba844af492ec2cc4" +
            "4449c5697b326919703bac031cae7f60",

            "d75a980182b10ab7d54bfed3c964073a" +
            "0ee172f3daa62325af021a68f707511a",

            "",

            "e5564300c360ac729086e2cc806e828a" +
            "84877f1eb8e5d974d873e06522490155" +
            "5fb8821590a33bacc61e39701cf9b46b" +
            "d25bf5f0595bbe24655141438e7a100b"
        )
    }

    @Test
    fun rfc8032TestVector2() {
        verifyKnownAnswer(
            "4ccd089b28ff96da9db6c346ec114e0f" +
            "5b8a319f35aba624da8cf6ed4fb8a6fb",

            "3d4017c3e843895a92b70aa74d1b7ebc" +
            "9c982ccf2ec4968cc0cd55f12af4660c",

            "72",

            "92a009a9f0d4cab8720e820b5f642540" +
            "a2b27b5416503f8fb3762223ebdb69da" +
            "085ac1e43e15996e458f3613d0f11d8c" +
            "387b2eaeb4302aeeb00d291612bb0c00"
        )
    }

    @Test
    fun rfc8032TestVector3() {
        verifyKnownAnswer(
            "c5aa8df43f9f837bedb7442f31dcb7b1" +
            "66d38535076f094b85ce3a2e0b4458f7",

            "fc51cd8e6218a1a38da47ed00230f058" +
            "0816ed13ba3303ac5deb911548908025",

            "af82",

            "6291d657deec24024827e69c3abe01a3" +
            "0ce548a284743a445e3680d7db5ac3ac" +
            "18ff9b538d16f290ae67f760984dc659" +
            "4a7c15e9716ed28dc027beceea1ec40a"
        )
    }
}
