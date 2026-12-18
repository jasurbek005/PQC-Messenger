package com.example.pqcmessenger.media

import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CodingErrorAction

internal object MediaLimits {
    const val MAX_FILE = 2 * 1024 * 1024
    const val CHUNK = 128 * 1024
    const val MAX_CHUNKS = MAX_FILE / CHUNK
    const val TAG = 16
    const val HEADER = 46
    const val MAX_MANIFEST = HEADER + 127 + 255
    const val MAX_SEALED_MANIFEST = MAX_MANIFEST + TAG
    const val RECEIPT = 2 + 32 + 32

    fun count(size: Int): Int {
        require(size in 1..MAX_FILE)
        return (size - 1) / CHUNK + 1
    }

    fun chunkLength(size: Int, index: Int): Int {
        require(index in 0 until count(size))
        return minOf(CHUNK, size - index * CHUNK)
    }
}

internal class MediaManifest(
    val size: Int,
    digest: ByteArray,
    val mime: String,
    val filename: String
) {
    private val hash = digest.copyOf()
    val digest: ByteArray get() = hash.copyOf()
    val count = MediaLimits.count(size)

    init {
        require(hash.size == 32)
        require(validMime(mime))
        require(validName(filename).size in 1..255)
    }

    fun encode(): ByteArray {
        val type = mime.toByteArray(Charsets.US_ASCII)
        val name = validName(filename)
        return ByteBuffer.allocate(MediaLimits.HEADER + type.size + name.size)
            .put(MAGIC).put(1.toByte()).putInt(size).putShort(count.toShort())
            .put(hash).put(type.size.toByte()).putShort(name.size.toShort())
            .put(type).put(name).array()
    }

    companion object {
        private val MAGIC = byteArrayOf(0x50, 0x51, 0x4d, 0x46)
        private val MIME = Regex("[A-Za-z0-9!#$&^_.+\\-]+/[A-Za-z0-9!#$&^_.+\\-]+")

        private fun validMime(value: String): Boolean =
            value.length in 3..127 && MIME.matches(value)

        private fun validName(value: String): ByteArray {
            require(value.length in 1..255 && value.isNotBlank())
            require(value != "." && value != "..")
            require('/' !in value && '\\' !in value)
            var i = 0
            while (i < value.length) {
                val cp = Character.codePointAt(value, i)
                val kind = Character.getType(cp)
                require(!Character.isISOControl(cp) &&
                    kind != Character.FORMAT.toInt() &&
                    kind != Character.LINE_SEPARATOR.toInt() &&
                    kind != Character.PARAGRAPH_SEPARATOR.toInt())
                i += Character.charCount(cp)
            }
            val bytes = Charsets.UTF_8.newEncoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .encode(CharBuffer.wrap(value))
            return ByteArray(bytes.remaining()).also { bytes.get(it) }
        }

        private fun decodeUtf8(bytes: ByteArray): String =
            Charsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes)).toString()

        fun decode(encoded: ByteArray): MediaManifest {
            require(encoded.size in (MediaLimits.HEADER + 4)..MediaLimits.MAX_MANIFEST)
            val b = ByteBuffer.wrap(encoded)
            val magic = ByteArray(4).also { b.get(it) }
            require(magic.contentEquals(MAGIC) && b.get().toInt() == 1)
            val size = b.int
            val count = b.short.toInt() and 0xffff
            require(count == MediaLimits.count(size))
            val hash = ByteArray(32).also { b.get(it) }
            val mimeLen = b.get().toInt() and 0xff
            val nameLen = b.short.toInt() and 0xffff
            require(mimeLen in 3..127 && nameLen in 1..255)
            require(b.remaining() == mimeLen + nameLen)
            val mimeBytes = ByteArray(mimeLen).also { b.get(it) }
            require(mimeBytes.all { it.toInt() in 0x21..0x7e })
            val nameBytes = ByteArray(nameLen).also { b.get(it) }
            val result = MediaManifest(size, hash, String(mimeBytes, Charsets.US_ASCII), decodeUtf8(nameBytes))
            require(result.encode().contentEquals(encoded))
            return result
        }
    }
}
