package com.example.pqcmessenger.media

import java.io.InputStream

/** Local planning only. Never encode these sizes as a v1 transfer. */
internal enum class LargeMediaKind(mib: Int) {
    IMAGE(15), AUDIO(25), DOCUMENT(50), VIDEO(100);
    val limit = mib * 1024 * 1024
}

internal class LargeMediaPlan(kind: LargeMediaKind, val size: Long) {
    init { require(size in 1L..kind.limit.toLong()) }
    val count = ((size - 1) / MediaLimits.CHUNK + 1).toInt()
    val bitmapBytes = (count + 7) / 8

    fun length(index: Int): Int {
        require(index in 0 until count)
        return minOf(MediaLimits.CHUNK.toLong(), size - index.toLong() * MediaLimits.CHUNK).toInt()
    }

    /** Local progress hints only, never proof of delivery. Low bit first. */
    fun missing(bitmap: ByteArray): List<Int> {
        require(bitmap.size == bitmapBytes)
        val tail = count % 8
        if (tail != 0) require((bitmap.last().toInt() and 255) ushr tail == 0)
        return (0 until count).filter { (bitmap[it / 8].toInt() and (1 shl (it % 8))) == 0 }
    }

    /** Caller owns input. Borrowed buffer is valid only inside stage.
     * Use temporary staging; publish only after success and independent verification. */
    fun stream(input: InputStream, checkActive: () -> Unit, stage: (Int, ByteArray, Int) -> Unit) {
        val buffer = ByteArray(MediaLimits.CHUNK)
        try {
            for (index in 0 until count) {
                val n = length(index)
                var at = 0
                while (at < n) {
                    checkActive()
                    val read = input.read(buffer, at, n - at)
                    require(read in 1..(n - at)) { "Invalid or truncated input" }
                    at += read
                }
                checkActive()
                if (index == count - 1) require(input.read() == -1) { "Input exceeds declared size" }
                checkActive()
                stage(index, buffer, n)
                buffer.fill(0)
            }
            checkActive()
        } finally { buffer.fill(0) }
    }
}
