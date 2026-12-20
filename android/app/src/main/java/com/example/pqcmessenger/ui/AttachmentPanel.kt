package com.example.pqcmessenger.ui

import android.app.Activity
import com.example.pqcmessenger.crypto.MailStore
import com.example.pqcmessenger.media.MediaUpload
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.CancellationSignal
import android.provider.OpenableColumns
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.widget.*
import com.example.pqcmessenger.R
import com.example.pqcmessenger.crypto.AndroidIdentityVault
import com.example.pqcmessenger.crypto.IdentityVault
import kotlinx.coroutines.*

/** Image previews stay in memory. Documents remain metadata-only. */
internal class AttachmentPanel(
    private val host: Activity,
    private val scope: CoroutineScope,
    root: LinearLayout,
    bar: LinearLayout
) {
    private data class Request(val pin: IdentityVault.Pin, val image: Boolean)
    private data class Result(val request: Request, val uri: Uri)
    private val thumbnail = ImageView(host).apply {
        isSaveEnabled = false
        scaleType = ImageView.ScaleType.FIT_CENTER
        contentDescription = "Tanlangan rasm"
        setBackgroundResource(R.drawable.pqc_surface)
    }
    private var current: IdentityVault.Pin? = null
    private var launched: Request? = null
    private var pending: Result? = null
    private var query: Job? = null
    private var signal: CancellationSignal? = null
    private var version = 0
    private fun dp(n: Int) = PqcDesign.dp(host, n)
    private fun cell() = LinearLayout.LayoutParams(0, -2, 1f)
    private val toggle = ImageButton(host).apply {
        setImageResource(R.drawable.pqc_attach)
        setBackgroundResource(R.drawable.pqc_surface)
        contentDescription = "Fayl biriktirish"
        isSaveEnabled = false
        isEnabled = false
        alpha = 0.45f
    }
    private val panel = LinearLayout(host).apply {
        orientation = LinearLayout.VERTICAL
        setBackgroundResource(R.drawable.pqc_surface)
        setPadding(dp(10), dp(6), dp(10), dp(6))
        isSaveEnabled = false
        visibility = View.GONE
    }
    private val actions = LinearLayout(host).apply { gravity = Gravity.CENTER_VERTICAL }
    private val label = TextView(host).apply {
        setTextColor(host.getColor(R.color.pqc_text))
        textSize = 15f
        maxLines = 1
        ellipsize = TextUtils.TruncateAt.MIDDLE
        isSaveEnabled = false
    }
    private val note = TextView(host).apply {
        PqcDesign.secondary(this)
        textSize = 13f
        isSaveEnabled = false
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    private val sendImage = button("Rasmni yuborish") {}.apply { visibility = View.GONE }
    private var sending = false

    init {
        bar.addView(toggle, LinearLayout.LayoutParams(dp(48),dp(48)).apply { marginEnd = dp(6) })
        root.addView(panel, LinearLayout.LayoutParams(-1,-2).apply { bottomMargin = dp(8) })
        panel.addView(actions)
        panel.addView(note)
        panel.addView(sendImage, LinearLayout.LayoutParams(-1,-2))
        toggle.setOnClickListener { if (panel.visibility == View.VISIBLE) clear() else menu() }
    }

    private fun button(title: String, action: () -> Unit) = Button(host).apply {
        ChatDesign.secondaryButton(this)
        isSaveEnabled = false
        text = title
        minWidth = 0
        minimumWidth = 0
        minHeight = dp(48)
        setPadding(dp(4),0,dp(4),0)
        setTextColor(Color.rgb(94,234,212))
        setOnClickListener { action() }
    }

    private fun menu() {
        if (current == null || launched != null) return
        clear()
        actions.addView(button("Rasm") { pick(true) }, cell())
        actions.addView(button("Hujjat") { pick(false) }, cell())
        actions.addView(closeButton(), LinearLayout.LayoutParams(dp(48),dp(48)))
        note.text = "JPEG yoki PNG · 2 MiB va 12 MP gacha"
        panel.visibility = View.VISIBLE
        toggle.contentDescription = "Menyuni yopish"
    }

    private fun closeButton() = button("×") { clear() }.apply {
        textSize = 22f
        contentDescription = "Tanlovni bekor qilish"
    }

    private fun pick(image: Boolean) {
        val pin = current ?: return
        if (launched != null) return
        clear()
        launched = Request(pin, image)
        update()
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = if (image) "image/*" else "*/*"
            if (image) putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("image/jpeg", "image/png"))
            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, false)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        try {
            host.startActivityForResult(intent, CODE)
        } catch (_: RuntimeException) {
            launched = null
            update()
            Toast.makeText(host,"Fayl tanlagich ochilmadi",Toast.LENGTH_SHORT).show()
        }
    }

    fun result(code: Int, status: Int, data: Intent?): Boolean {
        if (code != CODE) return false
        val request = launched ?: return true
        launched = null
        update()
        if (status != Activity.RESULT_OK) return true
        val uri = data?.data
        if (uri == null || uri.scheme != "content" || uri.authority.isNullOrBlank() ||
            data.clipData != null || uri.toString().length > 8192) {
            Toast.makeText(host,"Bitta rasm yoki hujjat tanlang",Toast.LENGTH_SHORT).show()
            return true
        }
        pending = Result(request, uri)
        consume()
        return true
    }

    fun bind(pin: IdentityVault.Pin) {
        if (current != null && current != pin) clear()
        current = pin
        update()
        consume()
    }

    private fun update() {
        toggle.isEnabled = current != null && launched == null && !sending
        toggle.alpha = if (toggle.isEnabled) 1f else 0.45f
    }

    private fun consume() {
        val selected = pending ?: return
        val pin = current ?: return
        pending = null
        if (selected.request.pin != pin) return
        clear()
        val run = version
        val cancel = CancellationSignal()
        signal = cancel
        actions.addView(label, cell())
        actions.addView(closeButton(), LinearLayout.LayoutParams(dp(48),dp(48)))
        label.text = "Fayl tekshirilmoqda…"
        note.text = "Fayl yuborilmaydi"
        panel.visibility = View.VISIBLE
        toggle.contentDescription = "Tanlovni bekor qilish"
        val app = host.applicationContext
        if (selected.request.image) {
            label.text = "Rasm ochilmoqda…"
            query = scope.launch {
                try {
                    val preview = withContext(Dispatchers.IO) {
                        val vault = AndroidIdentityVault.open(app)
                        vault.requireCurrent(pin)
                        val image = ImagePreview.load(app.contentResolver, selected.uri, cancel)
                        vault.requireCurrent(pin)
                        image
                    }
                    if (version != run || current != pin || host.isFinishing || host.isDestroyed) return@launch
                    thumbnail.setImageBitmap(preview.bitmap)
                    actions.addView(thumbnail, 0, LinearLayout.LayoutParams(dp(76), dp(76)).apply {
                        marginEnd = dp(10)
                    })
                    label.text = "${preview.width} × ${preview.height}"
                    note.text = AttachmentLabel.size(preview.size.toLong()) +
                        " · Asl rasmda joylashuv ma’lumoti bo‘lishi mumkin."
                    sendImage.visibility = View.VISIBLE
                    sendImage.setOnClickListener {
                        if (run == version && current == pin && !sending && !host.isFinishing && !host.isDestroyed)
                            send(selected, preview.binding, cancel, run)
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (_: OutOfMemoryError) {
                    imageFailure(run, pin)
                } catch (_: Exception) {
                    imageFailure(run, pin)
                }
            }
            return
        }
        query = scope.launch {
            try {
                val info = withContext(Dispatchers.IO) {
                    val vault = AndroidIdentityVault.open(app)
                    vault.requireCurrent(pin)
                    val cols = arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)
                    val result = app.contentResolver.query(selected.uri,cols,null,null,null,cancel)?.use { cursor ->
                        check(cursor.moveToFirst())
                        val ni = cursor.getColumnIndex(cols[0])
                        val si = cursor.getColumnIndex(cols[1])
                        val raw = if (ni >= 0 && !cursor.isNull(ni)) cursor.getString(ni) else null
                        val size = if (si >= 0 && !cursor.isNull(si)) cursor.getLong(si) else null
                        AttachmentLabel.name(raw,selected.request.image) to AttachmentLabel.size(size)
                    } ?: error("Missing metadata")
                    vault.requireCurrent(pin)
                    result
                }
                if (run == version && current == pin) {
                    label.text = info.first
                    note.text = info.second + " · Faqat matn yuboriladi"
                }
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) {
                if (run == version && current == pin) {
                    clear()
                    Toast.makeText(host,"Fayl ma’lumotini o‘qib bo‘lmadi",Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun send(selected: Result, binding: PreviewBinding, cancel: CancellationSignal, run: Int) {
        val pin = selected.request.pin
        val ctx = host.applicationContext
        sending = true
        sendImage.isEnabled = false
        toggle.isEnabled = false
        actions.getChildAt(actions.childCount - 1).isEnabled = false
        note.text = "Ruxsat tekshirilmoqda…"
        fun valid() = version == run && current == pin && !host.isFinishing && !host.isDestroyed
        query = scope.launch {
            var submitted = false
            var denied = false
            try {
                val store = MailStore(ctx, pin)
                if (!withContext(Dispatchers.IO) { store.mediaGrant(true) != null }) {
                    denied = true
                    if (valid()) note.text = "Media ruxsatlarida yuborish huquqini tasdiqlang."
                    return@launch
                }
                if (!valid()) return@launch
                note.text = "Rasm shifrlanmoqda…"
                val result = withContext(Dispatchers.IO) {
                    val id = ImagePreview.prepare(ctx.contentResolver, selected.uri, cancel, binding, store)
                    try {
                        withContext(Dispatchers.Main.immediate) {
                            check(valid())
                            note.text = "Rasm yuborilmoqda…"
                        }
                        ensureActive()
                        submitted = true
                        store.uploadMedia(id, resume = false)
                    } finally {
                        if (!submitted) store.discardUnsentImage(id)
                    }
                }
                if (valid()) note.text = when (result) {
                    MediaUpload.Outcome.STORED -> "Server saqladi. Yetkazish tasdig‘i kutilmoqda."
                    MediaUpload.Outcome.DELIVERED -> "Rasm yetkazildi."
                    MediaUpload.Outcome.REJECTED -> "Suhbatdosh rasmni rad etdi."
                    MediaUpload.Outcome.CANCELLED -> "Yuborish bekor qilindi."
                    MediaUpload.Outcome.EXPIRED -> "Rasmning muddati tugadi."
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                if (valid()) note.text = if (submitted)
                    "Natija noma’lum. Takror yuborishdan oldin holatni tekshiring."
                else "Yuborilmadi. Rasmni va ruxsatni tekshiring."
            } finally {
                if (valid()) {
                    sending = false
                    update()
                    actions.getChildAt(actions.childCount - 1).isEnabled = true
                    sendImage.isEnabled = true
                    if (!denied) {
                        sendImage.visibility = View.GONE
                        sendImage.setOnClickListener(null)
                    }
                }
            }
        }
    }

    private fun imageFailure(run: Int, pin: IdentityVault.Pin) {
        if (version != run || current != pin || host.isDestroyed || host.isFinishing) return
        clear()
        Toast.makeText(host, "Rasm ochilmadi. JPEG yoki PNG, 2 MiB va 12 MP gacha tanlang.",
            Toast.LENGTH_LONG).show()
    }

    private fun clear() {
        version++
        sending = false
        sendImage.visibility = View.GONE
        sendImage.setOnClickListener(null)
        sendImage.isEnabled = true
        query?.cancel()
        query = null
        // A provider may block on close. Never wait for it on the UI thread.
        signal?.let { previous ->
            Dispatchers.IO.dispatch(kotlin.coroutines.EmptyCoroutineContext, Runnable {
                runCatching { previous.cancel() }
            })
        }
        thumbnail.setImageDrawable(null)
        signal = null
        pending = null
        actions.removeAllViews()
        label.text = ""
        note.text = ""
        panel.visibility = View.GONE
        toggle.contentDescription = "Fayl biriktirish"
    }

    // Keep only the original request across the external picker. A recreated
    // Activity has no request and ignores any late result.
    fun unbind() {
        current = null
        clear()
        update()
    }

    private companion object { const val CODE = 1451 }
}
