package com.example.pqcmessenger.ui

import java.io.InputStream

internal object ImagePreviewPolicy {
    const val EDGE = 384
    const val LIMIT = 2 * 1024 * 1024
    private val png = byteArrayOf(-119, 80, 78, 71, 13, 10, 26, 10)
    private val jpeg = byteArrayOf(-1, -40, -1)

    fun read(input: InputStream, bytes: ByteArray, checkpoint: () -> Unit): Int {
        require(bytes.size == LIMIT + 1)
        var n = 0
        while (n <= LIMIT) {
            checkpoint()
            val count = input.read(bytes, n, minOf(16384, bytes.size - n))
            if (count == -1) break
            require(count in 1..minOf(16384, bytes.size - n))
            n += count
        }
        checkpoint()
        require(n in 1..LIMIT)
        return n
    }

    fun format(bytes: ByteArray, n: Int, mime: String?): String {
        require(n in 1..minOf(bytes.size, LIMIT))
        fun matches(offset: Int, signature: ByteArray) =
            offset >= 0 && offset + signature.size <= n &&
                signature.indices.all { bytes[offset + it] == signature[it] }
        val actual = when {
            matches(0, png) && matches(n - 12, byteArrayOf(0,0,0,0,73,69,78,68,-82,66,96,-126)) -> "image/png"
            matches(0, jpeg) && matches(n - 2, byteArrayOf(-1,-39)) -> "image/jpeg"
            else -> throw IllegalArgumentException()
        }
        require(mime == null || mime.equals(actual, ignoreCase = true))
        return actual
    }

    fun sample(width: Int, height: Int): Int {
        require(width in 1..8192 && height in 1..8192 && width.toLong() * height <= 12_000_000)
        var factor = 1
        while (maxOf(width, height) > EDGE * factor) factor *= 2
        return factor
    }
}
