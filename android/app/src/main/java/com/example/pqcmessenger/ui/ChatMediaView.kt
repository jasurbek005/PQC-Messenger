package com.example.pqcmessenger.ui

import android.app.Activity
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.widget.*
import com.example.pqcmessenger.crypto.MailStore
import com.example.pqcmessenger.media.ChatAttachment
import android.view.TextureView
import kotlinx.coroutines.*

/** Main-thread views. Decode one bounded verified snapshot at a time. */
internal class ChatMediaView(private val host: Activity, private val scope: CoroutineScope) {
    private data class Card(val name: String, val image: ImagePreview?, val kind: ChatFileType)
    private val player = BubblePlayer(scope)
    fun stopPlayback() = player.stop()
    private val cache = mutableMapOf<String,Card>()
    private var loader: Job? = null
    private var generation = 0
    private fun dp(n:Int) = PqcDesign.dp(host,n)
    fun clear() {
        generation++
        player.stop()
        loader?.cancel()
        loader = null
        cache.clear()
    }

    fun draw(store: MailStore, parent: LinearLayout, files: List<ChatAttachment>, sequences: List<Long>,
             text: (Int) -> Unit, open: (ChatAttachment) -> Unit, scroll: ScrollView) {
        player.stop()
        loader?.cancel()
        val token = ++generation
        cache.keys.retainAll(files.map { it.key }.toSet())
        val waiting = mutableListOf<Pair<ChatAttachment,(Card) -> Unit>>()
        val positions = files.groupBy { it.position(sequences) }
        for (pos in 0..sequences.size) {
            if (pos > 0) text(pos-1)
            for (item in positions[pos].orEmpty()) {
                val paint = bubble(store,parent,item) { if (token == generation) { player.stop(); open(item) } }
                val cached = cache[item.key]
                if (cached != null) paint(cached) else waiting.add(item to paint)
            }
        }
        loader = scope.launch {
            for ((item,paint) in waiting.asReversed()) {
                ensureActive()
                val card = try {
                    withContext(Dispatchers.IO) {
                        store.media().readChatFile(item) { bytes,meta ->
                            val kind = ChatFileType.detect(meta.filename,meta.mime)
                            val image = if (kind == ChatFileType.PHOTO)
                                runCatching { ImagePreview.received(bytes,meta.mime.takeIf { it.startsWith("image/") }) }.getOrNull()
                                else null
                            Card(AttachmentLabel.name(meta.filename,false),image,kind)
                        }
                    }
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) { null }
                catch (_: OutOfMemoryError) { null }
                if (token != generation || host.isFinishing || host.isDestroyed) return@launch
                if (card != null) cache[item.key] = card
                val atBottom = !scroll.canScrollVertically(1)
                paint(card ?: Card("Ochish uchun bosing",null,ChatFileType.FILE))
                if (atBottom) scroll.post {
                    if (token == generation) scroll.fullScroll(ScrollView.FOCUS_DOWN)
                }
            }
        }
    }

    private fun bubble(store: MailStore, parent: LinearLayout, item: ChatAttachment, open: () -> Unit): (Card) -> Unit {
        val width = minOf(dp(260),host.resources.displayMetrics.widthPixels * 7 / 10)
        val panel = LinearLayout(host).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(4),dp(4),dp(4),dp(4))
            background = GradientDrawable().apply {
                cornerRadius = dp(17).toFloat()
                setColor(if (item.outgoing) Color.rgb(13,94,89) else Color.rgb(29,42,60))
            }
            isSaveEnabled = false
            setOnClickListener { open() }
        }
        val picture = ImageView(host).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            isSaveEnabled = false
            background = GradientDrawable().apply {
                cornerRadius = dp(13).toFloat()
                setColor(Color.rgb(14,26,39))
            }
            clipToOutline = true
            contentDescription = "Rasmni ochish"
            visibility = View.GONE
        }
        val title = TextView(host).apply {
            setTextColor(Color.WHITE)
            textSize = 15f
            text = "Fayl ochilmoqda…"
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.MIDDLE
            setPadding(dp(10),dp(10),dp(10),dp(8))
            isSaveEnabled = false
        }
        val caption = TextView(host).apply {
            text = AttachmentLabel.size(item.size.toLong()) + "  ·  " + item.label()
            textSize = 12f
            gravity = if (item.outgoing) Gravity.END else Gravity.START
            setPadding(dp(7),dp(5),dp(7),dp(3))
            setTextColor(if (item.outgoing) Color.rgb(178,247,232) else Color.rgb(194,208,227))
            isSaveEnabled = false
        }
        val video = TextureView(host).apply {
            visibility = View.GONE
            isSaveEnabled = false
        }
        panel.setOnLongClickListener { open(); true }
        panel.addView(video,-1,width*9/16)
        panel.addView(picture,-1,width)
        panel.addView(title,-1,-2)
        panel.addView(caption,-1,-2)
        parent.addView(panel,LinearLayout.LayoutParams(width,-2).apply {
            gravity = if (item.outgoing) Gravity.END else Gravity.START
            setMargins(0,dp(4),0,dp(4))
        })
        return { card ->
            val photo = card.image
            if (photo != null) {
                title.visibility = View.GONE
                picture.layoutParams.height = (width * photo.height / photo.width).coerceIn(dp(104),dp(304))
                picture.setImageBitmap(photo.bitmap)
                picture.visibility = View.VISIBLE
            } else if (card.kind == ChatFileType.AUDIO || card.kind == ChatFileType.VIDEO) {
                title.text = "▶  " + card.kind.title + "  ·  " + card.name
                panel.setOnClickListener { player.play(store,item,title,video,card.kind == ChatFileType.VIDEO) }
            } else title.text = "📎  " + card.name
        }
    }
}
