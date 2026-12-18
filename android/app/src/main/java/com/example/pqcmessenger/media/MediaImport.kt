package com.example.pqcmessenger.media

import java.io.InputStream

/** The caller owns the stream. No size hint, reset or plaintext temp file. */
internal object MediaImport {
    fun encode(input: InputStream, sender: MediaSender, checkActive: () -> Unit): List<ByteArray> {
        val buffer = ByteArray(MediaLimits.CHUNK)
        val sealed = ArrayList<ByteArray>(MediaLimits.MAX_CHUNKS)
        try {
            while (sealed.size < MediaLimits.MAX_CHUNKS) {
                var used = 0
                while (used < buffer.size) {
                    check(!Thread.currentThread().isInterrupted)
                    val n = input.read(buffer, used, buffer.size - used)
                    if (n == -1) break
                    require(n in 1..(buffer.size - used)) { "Invalid media stream" }
                    used += n
                }
                if (used == 0) break
                checkActive()
                val part = if (used == buffer.size) buffer else buffer.copyOf(used)
                try { sealed.add(sender.sealChunk(part)) } finally { part.fill(0) }
                if (used < buffer.size) break
            }
            require(sealed.isNotEmpty()) { "Empty media" }
            if (sealed.size == MediaLimits.MAX_CHUNKS) require(input.read() == -1) { "Media too large" }
            return sealed
        } finally { buffer.fill(0) }
    }
}
