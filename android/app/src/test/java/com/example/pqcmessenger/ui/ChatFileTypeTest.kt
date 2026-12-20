package com.example.pqcmessenger.ui

import org.junit.Assert.*
import org.junit.Test

class ChatFileTypeTest {
    private fun type(name: String) = ChatFileType.detect(name,"application/octet-stream")

    @Test fun oldPhotoAndDocumentPicker() {
        assertEquals(ChatFileType.PHOTO,ChatFileType.detect("image","image/jpeg"))
        assertEquals(ChatFileType.PHOTO,type("sayohat.PNG"))
    }

    @Test fun video() {
        for (name in listOf("clip.MP4","a.b.webm","a.mov","v.3gp","x.mkv"))
            assertEquals(ChatFileType.VIDEO,type(name))
    }

    @Test fun audio() {
        for (name in listOf("voice.opus","nota.mp3","t.M4A","f.wav","f.oga.ogg"))
            assertEquals(ChatFileType.AUDIO,type(name))
    }

    @Test fun documentsStayFiles() {
        for (name in listOf("x.pdf","a.mp4.exe","mp3","no_extension","a.txt","a.zip"))
            assertEquals(ChatFileType.FILE,type(name))
    }

    @Test fun mimeAndSafeNames() {
        assertEquals(ChatFileType.AUDIO,ChatFileType.detect("file","audio/mp4"))
        assertEquals(ChatFileType.VIDEO,ChatFileType.detect("file","video/mp4"))
        assertTrue(FileBinding.exportName("audio.opus").endsWith(".opus"))
        assertTrue(FileBinding.exportName("a.mp4.apk").endsWith(".bin"))
    }
}
