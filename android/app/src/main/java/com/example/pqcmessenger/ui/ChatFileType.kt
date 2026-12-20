package com.example.pqcmessenger.ui

internal enum class ChatFileType(val title: String) {
    PHOTO("Rasm"), VIDEO("Video"), AUDIO("Audio"), FILE("Fayl");

    companion object {
        fun detect(name: String, mime: String): ChatFileType {
            if (mime == "image/jpeg" || mime == "image/png") return PHOTO
            if (mime.startsWith("video/")) return VIDEO
            if (mime.startsWith("audio/")) return AUDIO
            return when (name.substringAfterLast('.', "").lowercase()) {
                "jpg","jpeg","png" -> PHOTO
                "mp4","mov","mkv","webm","3gp","m4v" -> VIDEO
                "mp3","m4a","ogg","opus","wav","aac","flac","amr" -> AUDIO
                else -> FILE
            }
        }
    }
}
