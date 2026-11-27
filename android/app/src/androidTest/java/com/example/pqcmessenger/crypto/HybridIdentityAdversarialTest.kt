package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.Random

@RunWith(AndroidJUnit4::class)
class HybridIdentityAdversarialTest {

    private lateinit var identity: HybridIdentity
    private lateinit var pair: HybridIdentity.KeyPair

    private val message =
        "PQC Messenger adversarial test".toByteArray()

    private val context =
        "PQC-Messenger-Adversarial-v1".toByteArray()

    private val random = Random(20261127L)

    @Before
    fun setup() {
        identity = HybridIdentity()
        pair = identity.generateKeyPair()
    }

    private fun randomBytes(size: Int): ByteArray {
        return ByteArray(size).also {
            random.nextBytes(it)
        }
    }

    private fun signature(): ByteArray {
        return identity.sign(
            pair.privateKey,
            message,
            context
        )
    }

    private fun assertRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid input accepted")
        } catch (_: IllegalArgumentException) {
            // Expected validation failure.
        }
    }

    @Test
    fun randomMalformedSignaturesRejected() {

        repeat(1000) { index ->

            val malformed = randomBytes(3373)

            assertFalse(
                "Random signature case $index",
                identity.verify(
                    pair.publicKey,
                    message,
                    malformed,
                    context
                )
            )
        }
    }

    @Test
    fun randomPublicKeyInputsHandled() {

        val signed = signature()

        repeat(256) { index ->

            val encoded = randomBytes(1984)

            val decoded = try {
                identity.decodePublicKey(encoded)
            } catch (_: IllegalArgumentException) {
                null
            }

            if (decoded != null) {

                assertFalse(
                    "Random public key case $index",
                    identity.verify(
                        decoded,
                        message,
                        signed,
                        context
                    )
                )
            }
        }
    }

    @Test
    fun singleBitSignatureMutationsRejected() {

        val signed = signature()

        repeat(256) { index ->

            val changed = signed.copyOf()

            val position = if (index < 128) {
                random.nextInt(3309)
            } else {
                3309 + random.nextInt(64)
            }

            val bit = 1 shl random.nextInt(8)

            changed[position] =
                (changed[position].toInt() xor bit)
                    .toByte()

            assertFalse(
                "Mutation $index at byte $position",
                identity.verify(
                    pair.publicKey,
                    message,
                    changed,
                    context
                )
            )
        }
    }

    @Test
    fun everyValidContextLengthWorks() {

        for (size in 0..255) {

            val ctx = randomBytes(size)

            val signed = identity.sign(
                pair.privateKey,
                message,
                ctx
            )

            assertTrue(
                "Context length $size",
                identity.verify(
                    pair.publicKey,
                    message,
                    signed,
                    ctx
                )
            )
        }
    }

    @Test
    fun mixedSignaturesFromDifferentKeysRejected() {

        val other = identity.generateKeyPair()

        val first = signature()

        val second = identity.sign(
            other.privateKey,
            message,
            context
        )

        val mixedA =
            first.copyOfRange(0, 3309) +
            second.copyOfRange(3309, 3373)

        val mixedB =
            second.copyOfRange(0, 3309) +
            first.copyOfRange(3309, 3373)

        assertFalse(
            identity.verify(
                pair.publicKey,
                message,
                mixedA,
                context
            )
        )

        assertFalse(
            identity.verify(
                pair.publicKey,
                message,
                mixedB,
                context
            )
        )
    }

    @Test
    fun mixedPublicKeyComponentsRejected() {

        val other = identity.generateKeyPair()

        val first =
            identity.encodePublicKey(pair.publicKey)

        val second =
            identity.encodePublicKey(other.publicKey)

        val mixedA = identity.decodePublicKey(
            first.copyOfRange(0, 1952) +
            second.copyOfRange(1952, 1984)
        )

        val mixedB = identity.decodePublicKey(
            second.copyOfRange(0, 1952) +
            first.copyOfRange(1952, 1984)
        )

        val signed = signature()

        assertFalse(
            identity.verify(
                mixedA, message, signed, context
            )
        )

        assertFalse(
            identity.verify(
                mixedB, message, signed, context
            )
        )
    }

    @Test
    fun invalidEd25519PointEncodingsRejected() {

        val invalidPoints = listOf(
            ByteArray(32),
            ByteArray(32).also { it[0] = 1 },
            ByteArray(32) { 0xFF.toByte() },
            ByteArray(32) { 0xFF.toByte() }.also {
                it[0] = 0xED.toByte()
                it[31] = 0x7F.toByte()
            }
        )

        val original =
            identity.encodePublicKey(pair.publicKey)

        for (point in invalidPoints) {

            val changed = original.copyOf()

            point.copyInto(
                changed,
                destinationOffset = 1952
            )

            assertRejected {
                identity.decodePublicKey(changed)
            }
        }
    }

    @Test
    fun noncanonicalEd25519ScalarRejected() {

        val signed = signature()

        signed.fill(
            0xFF.toByte(),
            3341,
            3373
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
    fun decodedPublicKeyOwnsItsInput() {

        val encoded =
            identity.encodePublicKey(pair.publicKey)

        val expected = encoded.copyOf()

        val decoded =
            identity.decodePublicKey(encoded)

        encoded.fill(0)

        assertArrayEquals(
            expected,
            identity.encodePublicKey(decoded)
        )

        assertTrue(
            identity.verify(
                decoded,
                message,
                signature(),
                context
            )
        )
    }

    @Test
    fun encodedPublicKeyIsDefensiveCopy() {

        val first =
            identity.encodePublicKey(pair.publicKey)

        val expected = first.copyOf()

        first.fill(0)

        assertArrayEquals(
            expected,
            identity.encodePublicKey(pair.publicKey)
        )
    }

    @Test
    fun publicKeyInterfaceExposesNoComponents() {

        val api = HybridIdentity.PublicKey::class.java

        assertTrue(api.isInterface)

        assertEquals(
            0,
            api.declaredMethods.size
        )

        assertEquals(
            0,
            api.declaredFields.size
        )
    }

    @Test
    fun privateKeyInterfaceExposesNoComponents() {

        val api = HybridIdentity.PrivateKey::class.java

        assertTrue(api.isInterface)

        assertEquals(
            0,
            api.declaredMethods.size
        )

        assertEquals(
            0,
            api.declaredFields.size
        )
    }
}
