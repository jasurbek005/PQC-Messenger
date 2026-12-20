package com.example.pqcmessenger.ui

import android.app.Activity
import android.app.Dialog
import android.view.Window
import android.view.WindowManager
import android.widget.*
import com.example.pqcmessenger.R
import com.example.pqcmessenger.crypto.MailStore
import com.example.pqcmessenger.media.MediaDownload
import com.example.pqcmessenger.media.ReceivedImage
import kotlinx.coroutines.*

/** All network actions require a visible, bound foreground chat. */
internal class MediaInboxPanel(
    private val host: Activity, private val scope: CoroutineScope, settings: LinearLayout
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
    private val open = button("Kelgan rasmlar") { bound?.let { show(it) } }.apply { isEnabled = false }
    init { settings.addView(open,LinearLayout.LayoutParams(-1,-2)) }

    fun bind(store: MailStore) {
        unbind()
        bound = store
        open.isEnabled = true
    }

    fun unbind() {
        bound = null
        open.isEnabled = false
        job?.cancel()
        job = null
        box?.dismiss()
        box = null
    }

    private fun show(store: MailStore) {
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
        lateinit var home: () -> Unit
        fun back() = action("Ortga") { home() }

        fun runTask(title: String, failure: String, work: suspend () -> Unit) {
            if (!current() || job?.isActive == true) return
            page(title)
            close()
            job = scope.launch {
                try { work() }
                catch (e: CancellationException) { throw e }
                catch (_: Exception) {
                    if (current()) { page("Amal yakunlanmadi"); label(failure); back() }
                } catch (_: OutOfMemoryError) {
                    if (current()) { page("Xotira yetarli emas"); close() }
                }
            }
        }

        fun view(id: ByteArray) {
            runTask("Rasm tekshirilmoqda…","Rasmni tekshirib yoki ochib bo‘lmadi.") {
                val preview = withContext(Dispatchers.IO) {
                    store.media().readReceived(id) { bytes,type -> ImagePreview.received(bytes,type) }
                }
                if (current()) {
                    page("Qabul qilingan rasm")
                    panel.addView(ImageView(host).apply {
                        isSaveEnabled = false
                        contentDescription = "Rasmning kichik nusxasi"
                        scaleType = ImageView.ScaleType.FIT_CENTER
                        setImageBitmap(preview.bitmap)
                    },-1,minOf(dp(300),host.resources.displayMetrics.heightPixels/2))
                    label("${preview.width} × ${preview.height} · " + AttachmentLabel.size(preview.size.toLong()))
                    back()
                    close()
                }
            }
        }

        fun archive(offset: Int) {
            runTask("Saqlangan rasmlar…","Mahalliy ro‘yxatni ochib bo‘lmadi.") {
                val rows = withContext(Dispatchers.IO) { store.media().received(offset) }
                if (current()) {
                    page("Shu qurilmada")
                    if (rows.isEmpty()) label("Hali qabul qilingan rasm yo‘q.")
                    rows.take(12).forEachIndexed { i,(id,size) ->
                        action("Rasm ${offset+i+1} · " + AttachmentLabel.size(size.toLong())) { view(id) }
                    }
                    if (offset > 0) action("Oldingi sahifa") { archive(offset-12) }
                    if (rows.size > 12) action("Keyingi sahifa") { archive(offset+12) }
                    back()
                }
            }
        }

        fun decide(item: MediaDownload.Invitation, decision: MediaDownload.Decision) {
            val accept = decision == MediaDownload.Decision.ACCEPT
            runTask(if (accept) "Rasm yuklanmoqda…" else "Rad etilmoqda…",
                "Natija tasdiqlanmadi. Saqlangan rasmlar va takliflar ro‘yxatini tekshiring.") {
                val result = store.decideMedia(item,decision)
                if (current()) {
                    if (result == MediaDownload.Outcome.RECEIPT_ACKNOWLEDGED) {
                        page("Rasm qabul qilindi")
                        action("Rasmni ochish") { view(item.id) }
                    } else page("Taklif rad etildi")
                    back()
                    close()
                }
            }
        }

        fun inbox() {
            runTask("Takliflar tekshirilmoqda…","Qabul qilish ruxsati, internet va media serverini tekshiring.") {
                val items = store.mediaInbox()
                if (current()) {
                    page("Yangi takliflar")
                    if (items.isEmpty()) label("Yangi taklif yo‘q.")
                    items.forEachIndexed { i,item ->
                        val meta = item.metadata
                        val name = AttachmentLabel.name(meta.filename,true)
                        val size = AttachmentLabel.size(meta.size.toLong())
                        action("${i+1}. $name · $size") {
                            page("Taklifni ko‘rib chiqish")
                            label(name)
                            label("${meta.mime} · $size")
                            if (ReceivedImage.supported(meta.mime)) {
                                label("Rozilikdan so‘ng yuklash uzilsa, suhbat qayta ochilganda davom etishi mumkin.")
                                action("Qabul qilish") { decide(item,MediaDownload.Decision.ACCEPT) }
                            } else label("Faqat JPEG va PNG rasmlarini qabul qilish mumkin.")
                            action("Rad etish") { decide(item,MediaDownload.Decision.REJECT) }
                            back()
                        }
                    }
                    back()
                }
            }
        }

        home = {
            page("Kelgan rasmlar")
            action("Yangi takliflarni tekshirish") { inbox() }
            action("Shu qurilmada saqlanganlar") { archive(0) }
            close()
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
        home()
        dialog.show()
        dialog.window?.setLayout(minOf(dp(420),host.resources.displayMetrics.widthPixels-dp(24)),-2)
    }
}
