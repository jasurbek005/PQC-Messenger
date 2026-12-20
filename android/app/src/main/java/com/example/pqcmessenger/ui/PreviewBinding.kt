package com.example.pqcmessenger.ui

import java.security.MessageDigest

/** Compare the exact encoded image, including metadata, before encryption. */
internal class PreviewBinding(bytes: ByteArray, private val count: Int, val mime: String) {
    val filename = when (mime) {
        "image/jpeg" -> "image.jpg"
        "image/png" -> "image.png"
        else -> error("Unsupported image")
    }
    private fun digest(data: ByteArray): ByteArray {
        require(count in 1..minOf(data.size, ImagePreviewPolicy.LIMIT))
        return MessageDigest.getInstance("SHA-256").apply { update(data, 0, count) }.digest()
    }
    private val expected = digest(bytes)
    fun matches(bytes: ByteArray, length: Int, type: String) =
        length == count && mime == type && bytes.size >= length &&
            MessageDigest.isEqual(expected, digest(bytes))
}
