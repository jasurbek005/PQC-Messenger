package com.example.pqcmessenger.ui

import java.security.MessageDigest

internal class FileBinding(bytes: ByteArray, val count: Int, val name: String) {
    private fun hash(data: ByteArray): ByteArray {
        require(count in 1..minOf(data.size, ImagePreviewPolicy.LIMIT))
        return MessageDigest.getInstance("SHA-256").apply { update(data,0,count) }.digest()
    }
    private val expected = hash(bytes)
    fun matches(data: ByteArray, n: Int) =
        n == count && data.size >= n && MessageDigest.isEqual(expected,hash(data))

    companion object {
        fun exportName(raw: String): String {
            val safe = AttachmentLabel.name(raw,false)
            val ext = safe.substringAfterLast('.', "").lowercase()
            val suffix = if (ext in setOf("pdf","txt","docx","xlsx","pptx","mp3","mp4","wav",
                    "png","jpg","jpeg","webp","ogg","zip","csv","mov","m4a","aac","webm","mkv","3gp","m4v","opus","flac","amr")) ext else "bin"
            val stem = safe.substringBeforeLast('.').take(60).replace(Regex("[^A-Za-z0-9_-]"),"_")
            return "PQC-" + stem.ifBlank { "file" } + "." + suffix
        }
    }
}
