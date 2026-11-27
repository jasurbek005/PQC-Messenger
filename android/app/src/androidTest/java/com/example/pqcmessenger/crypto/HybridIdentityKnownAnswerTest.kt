package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.security.Security

/**
 * RFC 10073 Appendix E:
 * MLDSA65-Ed25519-SHA512 public verification vectors.
 *
 * Tests the production HybridIdentity implementation.
 */
@RunWith(AndroidJUnit4::class)
class HybridIdentityKnownAnswerTest {

    private lateinit var identity: HybridIdentity
    private lateinit var publicKey: HybridIdentity.PublicKey

    private lateinit var rawPublicKey: ByteArray
    private lateinit var message: ByteArray
    private lateinit var context: ByteArray
    private lateinit var signature: ByteArray
    private lateinit var signatureWithContext: ByteArray

    private fun read(name: String): ByteArray {

        val assets = InstrumentationRegistry
            .getInstrumentation()
            .context.assets

        return assets.open(
            "crypto/composite-rfc10073/$name.bin"
        ).use {
            it.readBytes()
        }
    }

    @Before
    fun setup() {

        identity = HybridIdentity()

        rawPublicKey = read("pk")
        message = read("m")
        context = read("ctx")
        signature = read("s")
        signatureWithContext = read("sWithContext")

        publicKey = identity.decodePublicKey(
            rawPublicKey
        )
    }

    @Test
    fun rfcVectorLengths() {

        assertEquals(1984, rawPublicKey.size)
        assertEquals(44, message.size)
        assertEquals(71, context.size)
        assertEquals(3373, signature.size)
        assertEquals(3373, signatureWithContext.size)
    }

    @Test
    fun rfcPublicKeyRoundtrip() {

        assertArrayEquals(
            rawPublicKey,
            identity.encodePublicKey(publicKey)
        )
    }

    @Test
    fun rfcSignatureWithoutContext() {

        assertTrue(
            identity.verify(
                publicKey,
                message,
                signature
            )
        )
    }

    @Test
    fun rfcSignatureWithContext() {

        assertTrue(
            identity.verify(
                publicKey,
                message,
                signatureWithContext,
                context
            )
        )
    }

    @Test
    fun rfcMissingContextRejected() {

        assertFalse(
            identity.verify(
                publicKey,
                message,
                signatureWithContext
            )
        )
    }

    @Test
    fun rfcUnexpectedContextRejected() {

        assertFalse(
            identity.verify(
                publicKey,
                message,
                signature,
                context
            )
        )
    }

    @Test
    fun rfcModifiedMessageRejected() {

        val changed = message.copyOf()

        changed[0] =
            (changed[0].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                publicKey,
                changed,
                signature
            )
        )
    }

    @Test
    fun rfcModifiedContextRejected() {

        val changed = context.copyOf()

        changed[0] =
            (changed[0].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                publicKey,
                message,
                signatureWithContext,
                changed
            )
        )
    }

    @Test
    fun rfcModifiedMlDsaRejected() {

        val changed = signature.copyOf()

        changed[100] =
            (changed[100].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                publicKey,
                message,
                changed
            )
        )
    }

    @Test
    fun rfcModifiedEd25519Rejected() {

        val changed = signature.copyOf()

        changed[3309] =
            (changed[3309].toInt() xor 1).toByte()

        assertFalse(
            identity.verify(
                publicKey,
                message,
                changed
            )
        )
    }

    @Test
    fun rfcMixedComponentsRejected() {

        val mixed = signature.copyOf()

        signatureWithContext.copyInto(
            mixed,
            destinationOffset = 3309,
            startIndex = 3309,
            endIndex = 3373
        )

        assertFalse(
            identity.verify(
                publicKey,
                message,
                mixed
            )
        )

        assertFalse(
            identity.verify(
                publicKey,
                message,
                mixed,
                context
            )
        )
    }

    @Test
    fun rfcMalformedSignatureLengthsRejected() {

        for (size in listOf(
            0, 1, 64, 3308, 3309,
            3372, 3374, 4096
        )) {

            assertFalse(
                "Signature length $size",
                identity.verify(
                    publicKey,
                    message,
                    signature.copyOf(size)
                )
            )
        }
    }

    @Test
    fun rfcOversizedContextRejected() {

        for (size in listOf(256, 257, 512, 1024)) {

            assertFalse(
                identity.verify(
                    publicKey,
                    message,
                    signature,
                    ByteArray(size)
                )
            )
        }
    }

    @Test
    fun rfcUnrelatedPublicKeyRejected() {

        val other = identity.generateKeyPair()

        assertFalse(
            identity.verify(
                other.publicKey,
                message,
                signature
            )
        )
    }

    @Test
    fun rfcVerificationPreservesProviders() {

        val before = Security.getProviders()

        assertTrue(
            identity.verify(
                publicKey,
                message,
                signature
            )
        )

        assertTrue(
            identity.verify(
                publicKey,
                message,
                signatureWithContext,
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
