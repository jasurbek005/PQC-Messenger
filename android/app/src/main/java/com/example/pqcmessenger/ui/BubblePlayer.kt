package com.example.pqcmessenger.ui

import android.graphics.SurfaceTexture
import android.media.MediaDataSource
import android.media.MediaPlayer
import android.view.Surface
import android.view.TextureView
import android.view.View
import android.widget.TextView
import android.widget.Toast
import com.example.pqcmessenger.crypto.MailStore
import com.example.pqcmessenger.media.ChatAttachment
import kotlinx.coroutines.*

/** Only opened by a tap, after full verification. Never writes a plaintext cache. */
internal class BubblePlayer(private val scope: CoroutineScope) {
    private class Source: MediaDataSource() {
        private var closed = false
        private var data = ByteArray(0)
        @Synchronized fun fill(bytes: ByteArray) {
            check(!closed && bytes.size in 1..ImagePreviewPolicy.LIMIT)
            data = bytes.copyOf()
        }
        @Synchronized override fun getSize() = data.size.toLong()
        @Synchronized override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int {
            if (size == 0) return 0
            if (closed || position < 0 || position >= data.size || offset < 0 ||
                size < 0 || offset > buffer.size - size) return -1
            val start = position.toInt()
            val n = minOf(size,data.size-start)
            data.copyInto(buffer,offset,start,start+n)
            return n
        }
        @Synchronized override fun close() {
            closed = true
            data.fill(0)
            data = ByteArray(0)
        }
    }

    private var active: TextView? = null
    private var cleanup: (() -> Unit)? = null
    private var toggle: (() -> Unit)? = null
    fun stop() {
        active = null
        toggle = null
        val close = cleanup
        cleanup = null
        close?.invoke()
    }

    fun play(store: MailStore, item: ChatAttachment, title: TextView, video: TextureView, isVideo: Boolean) {
        if (active === title) { toggle?.invoke(); return }
        stop()
        active = title
        val original = title.text
        title.text = "Tekshirilmoqda…"
        val source = Source()
        var job: Job? = null
        var player: MediaPlayer? = null
        var surface: Surface? = null
        cleanup = {
            job?.cancel()
            video.surfaceTextureListener = null
            runCatching { player?.release() }
            surface?.release()
            source.close()
            video.visibility = View.GONE
            title.text = original
        }
        fun failed() {
            if (active === title) {
                stop()
                Toast.makeText(title.context,"Ijro etib bo‘lmadi. Saqlash uchun faylni bosib turing.",Toast.LENGTH_LONG).show()
            }
        }
        fun preparePlayback(texture: SurfaceTexture?) {
            if (active !== title || job != null) return
            job = scope.launch {
                try {
                    withContext(Dispatchers.IO) {
                        store.media().readChatFile(item) { bytes,_ -> source.fill(bytes) }
                    }
                    if (active !== title) return@launch
                    val p = MediaPlayer()
                    player = p
                    if (texture != null) {
                        surface = Surface(texture)
                        p.setSurface(surface)
                    }
                    p.setOnErrorListener { mp,_,_ -> if (mp === player && active === title) failed(); true }
                    p.setOnCompletionListener { mp -> if (mp === player && active === title) stop() }
                    p.setOnPreparedListener { mp ->
                        if (active === title && mp === player) {
                            if (texture != null && mp.videoWidth > 0 && mp.videoHeight > 0) {
                                val h = (video.width.toLong()*mp.videoHeight/mp.videoWidth)
                                    .coerceIn(1L,video.resources.displayMetrics.heightPixels.toLong()/2)
                                video.layoutParams = video.layoutParams.apply { height = h.toInt() }
                            }
                            toggle = {
                                try {
                                    if (mp.isPlaying) { mp.pause(); title.text = "▶  Davom ettirish" }
                                    else { mp.start(); title.text = "Ⅱ  Pauza" }
                                } catch (_: Exception) { failed() }
                            }
                            toggle?.invoke()
                        }
                    }
                    p.setDataSource(source)
                    p.prepareAsync()
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) { failed() }
                catch (_: OutOfMemoryError) { failed() }
            }
        }
        if (isVideo) {
            video.surfaceTextureListener = object: TextureView.SurfaceTextureListener {
                override fun onSurfaceTextureAvailable(s: SurfaceTexture,w: Int,h: Int) = preparePlayback(s)
                override fun onSurfaceTextureSizeChanged(s: SurfaceTexture,w: Int,h: Int) {}
                override fun onSurfaceTextureUpdated(s: SurfaceTexture) {}
                override fun onSurfaceTextureDestroyed(s: SurfaceTexture): Boolean {
                    if (active === title) stop()
                    return true
                }
            }
            video.visibility = View.VISIBLE
            if (video.isAvailable) video.surfaceTexture?.let { preparePlayback(it) }
        } else preparePlayback(null)
    }
}
