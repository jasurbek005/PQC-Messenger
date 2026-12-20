package com.example.pqcmessenger.ui

import android.app.Activity
import com.example.pqcmessenger.media.ChatAttachment
import android.app.Dialog
import android.view.Window
import android.view.WindowManager
import android.widget.*
import com.example.pqcmessenger.R
import com.example.pqcmessenger.crypto.MailStore
import android.provider.MediaStore
import android.os.Build
import android.content.ContentValues
import kotlinx.coroutines.*

/** All network actions require a visible, bound foreground chat. */
internal class ChatFileViewer(
    private val host: Activity, private val scope: CoroutineScope
) {
    private var bound: MailStore? = null
    private var box: Dialog? = null
    private var job: Job? = null
    private fun dp(value: Int) = PqcDesign.dp(host,value)
    private fun button(title: String, action: () -> Unit) = Button(host).apply {
        ChatDesign.secondaryButton(this)
        isSaveEnabled = false
        text = title
        minHeight = dp(48)
        setOnClickListener { action() }
    }
    fun bind(store: MailStore) {
        unbind()
        bound = store
    }

    fun unbind() {
        bound = null
        job?.cancel()
        job = null
        box?.dismiss()
        box = null
    }

    fun openChat(item: ChatAttachment) { bound?.let { show(it,item) } }

    private fun show(store: MailStore, direct: ChatAttachment) {
        if (box != null || host.isFinishing || host.isDestroyed) return
        val dialog = Dialog(host)
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE)
        dialog.window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val panel = LinearLayout(host).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(host.getColor(R.color.pqc_background))
            setPadding(dp(16),dp(12),dp(16),dp(12))
        }
        val scroll = ScrollView(host).apply { addView(panel) }
        fun current() = bound === store && box === dialog && dialog.isShowing &&
            !host.isFinishing && !host.isDestroyed
        fun label(title: String, large: Boolean = false) {
            panel.addView(TextView(host).apply {
                text = title
                isSaveEnabled = false
                textSize = if (large) 20f else 15f
                setTextColor(host.getColor(if (large) R.color.pqc_text else R.color.pqc_text_secondary))
                setPadding(0,dp(8),0,dp(8))
            })
        }
        fun action(title: String, block: () -> Unit) {
            panel.addView(button(title) { if (current()) block() }, -1,-2)
        }
        fun page(title: String) {
            panel.removeAllViews()
            scroll.scrollTo(0,0)
            label(title,true)
        }
        fun close() = action("Yopish") { dialog.dismiss() }
        fun runTask(title: String, failure: String, work: suspend () -> Unit) {
            if (!current() || job?.isActive == true) return
            page(title)
            close()
            job = scope.launch {
                try { work() }
                catch (e: CancellationException) { throw e }
                catch (_: Exception) {
                    if (current()) { page("Amal yakunlanmadi"); label(failure); close() }
                } catch (_: OutOfMemoryError) {
                    if (current()) { page("Xotira yetarli emas"); close() }
                }
            }
        }

        fun save() {
            if (Build.VERSION.SDK_INT < 29) return
            runTask("Saqlanmoqda…","Faylni saqlab bo‘lmadi.") {
                val resolver = host.applicationContext.contentResolver
                withContext(Dispatchers.IO) {
                    val owner = currentCoroutineContext()
                    var pending: android.net.Uri? = null
                    try {
                        store.media().readChatFile(direct) { bytes,meta ->
                            owner.ensureActive()
                            val values = ContentValues().apply {
                                put(MediaStore.MediaColumns.DISPLAY_NAME, FileBinding.exportName(meta.filename))
                                put(MediaStore.MediaColumns.MIME_TYPE, "application/octet-stream")
                                put(MediaStore.MediaColumns.IS_PENDING, 1)
                            }
                            val dest = checkNotNull(resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI,values))
                            pending = dest
                            checkNotNull(resolver.openOutputStream(dest,"w")).use { it.write(bytes) }
                        }
                        owner.ensureActive()
                        val values = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING,0) }
                        check(resolver.update(checkNotNull(pending),values,null,null) == 1)
                        pending = null
                    } finally {
                        pending?.let { runCatching { resolver.delete(it,null,null) } }
                    }
                }
                if (current()) { page("Fayl Downloads papkasiga saqlandi"); close() }
            }
        }

        fun view() {
            runTask("Fayl tekshirilmoqda…","Faylni tekshirib yoki ochib bo‘lmadi.") {
                val (preview,meta) = withContext(Dispatchers.IO) {
                    store.media().readChatFile(direct) { bytes,meta ->
                        val bitmap = if (ChatFileType.detect(meta.filename,meta.mime) == ChatFileType.PHOTO)
                            runCatching { ImagePreview.received(bytes,meta.mime.takeIf { it.startsWith("image/") },large=true) }.getOrNull() else null
                        bitmap to meta
                    }
                }
                if (current()) {
                    if (preview == null) {
                        page(ChatFileType.detect(meta.filename,meta.mime).title)
                        label(AttachmentLabel.name(meta.filename,false))
                        label(AttachmentLabel.size(meta.size.toLong()))
                        if (Build.VERSION.SDK_INT >= 29) {
                            label("Saqlangan nusxa ilovadan tashqarida ham ochiladi.")
                            action("Downloads papkasiga saqlash") { save() }
                        }
                        close()
                        return@runTask
                    }
                        panel.removeAllViews()
                        panel.setPadding(0,0,0,0)
                        dialog.window?.setBackgroundDrawableResource(android.R.color.black)
                        dialog.window?.setLayout(-1,-1)
                        panel.setBackgroundColor(android.graphics.Color.BLACK)
                        panel.addView(ImageView(host).apply {
                            isSaveEnabled = false
                            contentDescription = "Rasmni yopish"
                            scaleType = ImageView.ScaleType.FIT_CENTER
                            setImageBitmap(preview.bitmap)
                            setOnClickListener { dialog.dismiss() }
                        },-1,(host.resources.displayMetrics.heightPixels - dp(132)).coerceAtLeast(dp(160)))
                        close()
                }
            }
        }

        dialog.setContentView(scroll)
        dialog.setOnDismissListener {
            panel.removeAllViews()
            if (box === dialog) {
                box = null
                job?.cancel()
                job = null
            }
        }
        box = dialog
        dialog.show()
        view()
        dialog.window?.setLayout(minOf(dp(420),host.resources.displayMetrics.widthPixels-dp(24)),-2)
    }
}
