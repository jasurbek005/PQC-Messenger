package com.example.pqcmessenger.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPublicKeyParameters
import org.bouncycastle.pqc.crypto.mlkem.MLKEMPrivateKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPrivateKeyParameters
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class KemImplicitRejectionTest {

    private val mlKem = MlKem768()
    private val xWing = XWingHybridKem()

    private fun flipBit(
        ciphertext: ByteArray,
        index: Int
    ): ByteArray {

        val modified = ciphertext.copyOf()

        modified[index] =
            (modified[index].toInt() xor 1).toByte()

        return modified
    }

    private fun verifyRejection(
        validSecret: ByteArray,
        modified: ByteArray,
        deterministic: Boolean,
        decapsulate: (ByteArray) -> ByteArray
    ) {

        val first = decapsulate(modified)

        try {
            assertEquals(32, first.size)

            assertFalse(
                validSecret.contentEquals(first)
            )

            if (deterministic) {

                val second = decapsulate(modified)

                try {
                    assertArrayEquals(first, second)
                } finally {
                    second.fill(0)
                }
            }

        } finally {
            first.fill(0)
        }
    }

    private fun withMlKem(
        block: (
            ByteArray,
            ByteArray,
            (ByteArray) -> ByteArray
        ) -> Unit
    ) {

        val pair = mlKem.generateKeyPair()

        val result = mlKem.encapsulate(
            pair.public as MLKEMPublicKeyParameters
        )

        val privateKey =
            pair.private as MLKEMPrivateKeyParameters

        try {
            block(
                result.ciphertext,
                result.sharedSecret
            ) { ciphertext ->
                mlKem.decapsulate(
                    privateKey, ciphertext
                )
            }
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    private fun withXWing(
        block: (
            ByteArray,
            ByteArray,
            (ByteArray) -> ByteArray
        ) -> Unit
    ) {

        val pair = xWing.generateKeyPair()

        val result = xWing.encapsulate(
            pair.public as XWingPublicKeyParameters
        )

        val privateKey =
            pair.private as XWingPrivateKeyParameters

        try {
            block(
                result.ciphertext,
                result.sharedSecret
            ) { ciphertext ->
                xWing.decapsulate(
                    privateKey, ciphertext
                )
            }
        } finally {
            result.sharedSecret.fill(0)
        }
    }

    @Test
    fun mlKemValidRoundTrip() {

        withMlKem { ciphertext, secret, decap ->

            val recovered = decap(ciphertext)

            try {
                assertArrayEquals(secret, recovered)
            } finally {
                recovered.fill(0)
            }
        }
    }

    @Test
    fun mlKemTamperedCiphertext() {

        withMlKem { ciphertext, secret, decap ->

            for (index in ciphertext.indices) {

                verifyRejection(
                    secret,
                    flipBit(ciphertext, index),
                    false,
                    decap
                )
            }
        }
    }

    @Test
    fun mlKemRejectionIsDeterministic() {

        withMlKem { ciphertext, secret, decap ->

            for (index in intArrayOf(
                0, 1, 255, 511, 767, 1087
            )) {
                verifyRejection(
                    secret,
                    flipBit(ciphertext, index),
                    true,
                    decap
                )
            }
        }
    }

    @Test
    fun mlKemZeroCiphertext() {

        withMlKem { _, secret, decap ->

            verifyRejection(
                secret,
                ByteArray(1088),
                true,
                decap
            )
        }
    }

    @Test
    fun mlKemAllFFCiphertext() {

        withMlKem { _, secret, decap ->

            verifyRejection(
                secret,
                ByteArray(1088) { 0xFF.toByte() },
                true,
                decap
            )
        }
    }

    @Test
    fun xWingValidRoundTrip() {

        withXWing { ciphertext, secret, decap ->

            val recovered = decap(ciphertext)

            try {
                assertArrayEquals(secret, recovered)
            } finally {
                recovered.fill(0)
            }
        }
    }

    @Test
    fun xWingTamperedMlKemComponent() {

        withXWing { ciphertext, secret, decap ->

            for (index in 0 until 1088) {

                verifyRejection(
                    secret,
                    flipBit(ciphertext, index),
                    false,
                    decap
                )
            }
        }
    }

    @Test
    fun xWingRejectionIsDeterministic() {

        withXWing { ciphertext, secret, decap ->

            for (index in intArrayOf(
                0, 1, 255, 511, 767, 1087
            )) {
                verifyRejection(
                    secret,
                    flipBit(ciphertext, index),
                    true,
                    decap
                )
            }
        }
    }

    @Test
    fun xWingZeroMlKemComponent() {

        withXWing { ciphertext, secret, decap ->

            val modified = ciphertext.copyOf()

            modified.fill(
                0.toByte(), 0, 1088
            )

            assertArrayEquals(
                ciphertext.copyOfRange(1088, 1120),
                modified.copyOfRange(1088, 1120)
            )

            verifyRejection(
                secret, modified, true, decap
            )
        }
    }

    @Test
    fun xWingAllFFMlKemComponent() {

        withXWing { ciphertext, secret, decap ->

            val modified = ciphertext.copyOf()

            modified.fill(
                0xFF.toByte(), 0, 1088
            )

            assertArrayEquals(
                ciphertext.copyOfRange(1088, 1120),
                modified.copyOfRange(1088, 1120)
            )

            verifyRejection(
                secret, modified, true, decap
            )
        }
    }
}
