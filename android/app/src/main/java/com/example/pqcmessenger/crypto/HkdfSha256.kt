package com.example.pqcmessenger.crypto

import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

object HkdfSha256 {

    private const val HASH_SIZE = 32
    private const val ALGORITHM = "HmacSHA256"

    fun deriveKey(
        inputKeyMaterial: ByteArray,
        salt: ByteArray,
        info: ByteArray,
        outputLength: Int = 32
    ): ByteArray {
        require(outputLength in 1..(255 * HASH_SIZE)) {
            "Invalid HKDF output length"
        }

        val extractMac = Mac.getInstance(ALGORITHM)
        val effectiveSalt = if (salt.isEmpty()) {
            ByteArray(HASH_SIZE)
        } else {
            salt
        }

        extractMac.init(SecretKeySpec(effectiveSalt, ALGORITHM))
        val prk = extractMac.doFinal(inputKeyMaterial)

        val output = ByteArray(outputLength)
        var previous = ByteArray(0)
        var offset = 0
        var counter = 1

        try {
            while (offset < outputLength) {
                val expandMac = Mac.getInstance(ALGORITHM)
                expandMac.init(SecretKeySpec(prk, ALGORITHM))
                expandMac.update(previous)
                expandMac.update(info)
                expandMac.update(counter.toByte())

                val block = expandMac.doFinal()
                val count = minOf(block.size, outputLength - offset)
                block.copyInto(output, offset, 0, count)

                previous.fill(0)
                previous = block
                offset += count
                counter++
            }

            return output
        } finally {
            prk.fill(0)
            previous.fill(0)
        }
    }
}
