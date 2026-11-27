package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.security.Security

@RunWith(AndroidJUnit4::class)
class HybridIdentityTest {

    private lateinit var identity: HybridIdentity
    private lateinit var pair: HybridIdentity.KeyPair

    private val message =
        "PQC Messenger hybrid identity test".toByteArray()

    private val context =
        "PQC-Messenger-Test-v1".toByteArray()

    @Before
    fun setup() {
        identity = HybridIdentity()
        pair = identity.generateKeyPair()
    }

    private fun assertRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid input accepted")
        } catch (_: IllegalArgumentException) {
            // Expected rejection.
        }
    }

    private fun signature(): ByteArray {
        return identity.sign(
            pair.privateKey, message, context
        )
    }

    @Test
    fun publicKeySize() {
        assertEquals(
            1984,
            identity.encodePublicKey(pair.publicKey).size
        )
    }

    @Test
    fun signatureSize() {
        assertEquals(3373, signature().size)
    }

    @Test
    fun validSignature() {
        assertTrue(
            identity.verify(
                pair.publicKey,
                message,
                signature(),
                context
            )
        )
    }

    @Test
    fun emptyMessage() {
        val empty = byteArrayOf()
        val signed = identity.sign(pair.privateKey, empty)

        assertTrue(
            identity.verify(pair.publicKey, empty, signed)
        )
    }

    @Test
    fun emptyContext() {
        val signed = identity.sign(
            pair.privateKey, message
        )

        assertTrue(
            identity.verify(pair.publicKey, message, signed)
        )
    }

    @Test
    fun maximumContext() {
        val ctx = ByteArray(255) { 0xA5.toByte() }

        val signed = identity.sign(
            pair.privateKey, message, ctx
        )

        assertTrue(
            identity.verify(
                pair.publicKey, message, signed, ctx
            )
        )
    }

    @Test
    fun oversizedSigningContextRejected() {
        for (size in listOf(256, 257, 512, 1024)) {
            assertRejected {
                identity.sign(
                    pair.privateKey,
                    message,
                    ByteArray(size)
                )
            }
        }
    }

    @Test
    fun oversizedVerificationContextRejected() {
        val signed = signature()

        for (size in listOf(256, 257, 512, 1024)) {
            assertFalse(
                identity.verify(
                    pair.publicKey,
                    message,
                    signed,
                    ByteArray(size)
                )
            )
        }
    }

    @Test
    fun modifiedMessageRejected() {
        val changed = message.copyOf()
        changed[0] = (changed[0].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                pair.publicKey,
                changed,
                signature(),
                context
            )
        )
    }

    @Test
    fun modifiedContextRejected() {
        val changed = context.copyOf()
        changed[0] = (changed[0].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                pair.publicKey,
                message,
                signature(),
                changed
            )
        )
    }

    @Test
    fun missingContextRejected() {
        assertFalse(
            identity.verify(
                pair.publicKey,
                message,
                signature()
            )
        )
    }

    @Test
    fun unexpectedContextRejected() {
        val signed = identity.sign(
            pair.privateKey, message
        )

        assertFalse(
            identity.verify(
                pair.publicKey,
                message,
                signed,
                context
            )
        )
    }

    @Test
    fun modifiedMlDsaSignatureRejected() {
        val signed = signature()
        signed[100] = (signed[100].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                pair.publicKey, message, signed, context
            )
        )
    }

    @Test
    fun modifiedEd25519SignatureRejected() {
        val signed = signature()
        signed[3309] =
            (signed[3309].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                pair.publicKey, message, signed, context
            )
        )
    }

    @Test
    fun zeroMlDsaComponentRejected() {
        val signed = signature()
        signed.fill(0, 0, 3309)

        assertFalse(
            identity.verify(
                pair.publicKey, message, signed, context
            )
        )
    }

    @Test
    fun zeroEd25519ComponentRejected() {
        val signed = signature()
        signed.fill(0, 3309, 3373)

        assertFalse(
            identity.verify(
                pair.publicKey, message, signed, context
            )
        )
    }

    @Test
    fun allZeroSignatureRejected() {
        assertFalse(
            identity.verify(
                pair.publicKey,
                message,
                ByteArray(3373),
                context
            )
        )
    }

    @Test
    fun malformedSignatureLengthsRejected() {
        val signed = signature()

        for (size in listOf(
            0, 1, 64, 3308, 3309,
            3372, 3374, 4096
        )) {
            assertFalse(
                "Signature length $size",
                identity.verify(
                    pair.publicKey,
                    message,
                    signed.copyOf(size),
                    context
                )
            )
        }
    }

    @Test
    fun malformedPublicKeyLengthsRejected() {
        val encoded =
            identity.encodePublicKey(pair.publicKey)

        for (size in listOf(
            0, 1, 32, 1952, 1983, 1985, 2048
        )) {
            assertRejected {
                identity.decodePublicKey(
                    encoded.copyOf(size)
                )
            }
        }
    }

    @Test
    fun invalidEd25519PublicKeyRejected() {
        val encoded =
            identity.encodePublicKey(pair.publicKey)

        encoded.fill(0, 1952, 1984)

        assertRejected {
            identity.decodePublicKey(encoded)
        }
    }

    @Test
    fun publicKeyRoundtrip() {
        val encoded =
            identity.encodePublicKey(pair.publicKey)

        val decoded =
            identity.decodePublicKey(encoded)

        assertArrayEquals(
            encoded,
            identity.encodePublicKey(decoded)
        )

        assertTrue(
            identity.verify(
                decoded, message, signature(), context
            )
        )
    }

    @Test
    fun unrelatedPublicKeyRejected() {
        val other = identity.generateKeyPair()

        assertFalse(
            identity.verify(
                other.publicKey,
                message,
                signature(),
                context
            )
        )
    }

    @Test
    fun randomizedSignaturesVerify() {
        val first = signature()
        val second = signature()

        assertFalse(first.contentEquals(second))

        assertTrue(
            identity.verify(
                pair.publicKey, message, first, context
            )
        )

        assertTrue(
            identity.verify(
                pair.publicKey, message, second, context
            )
        )
    }

    @Test
    fun independentKeyGeneration() {
        val mlKeys = mutableSetOf<String>()
        val edKeys = mutableSetOf<String>()

        repeat(100) {
            val generated = identity.generateKeyPair()

            val encoded = identity.encodePublicKey(
                generated.publicKey
            )

            val ml = encoded.copyOfRange(0, 1952)
            val ed = encoded.copyOfRange(1952, 1984)

            assertTrue(
                mlKeys.add(
                    android.util.Base64.encodeToString(
                        ml, android.util.Base64.NO_WRAP
                    )
                )
            )

            assertTrue(
                edKeys.add(
                    android.util.Base64.encodeToString(
                        ed, android.util.Base64.NO_WRAP
                    )
                )
            )
        }

        assertEquals(100, mlKeys.size)
        assertEquals(100, edKeys.size)
    }

    @Test
    fun globalProvidersUnchanged() {
        val before = Security.getProviders()

        val generated = identity.generateKeyPair()

        val signed = identity.sign(
            generated.privateKey, message, context
        )

        assertTrue(
            identity.verify(
                generated.publicKey,
                message,
                signed,
                context
            )
        )

        val after = Security.getProviders()

        assertEquals(before.size, after.size)

        for (i in before.indices) {
            assertSame(before[i], after[i])
        }
    }
}
