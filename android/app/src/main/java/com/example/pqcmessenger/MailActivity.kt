package com.example.pqcmessenger

import android.app.Activity
import android.content.Intent
import com.example.pqcmessenger.ui.AttachmentPanel
import com.example.pqcmessenger.ui.MediaPermissionPanel
import com.example.pqcmessenger.ui.ChatFileViewer
import com.example.pqcmessenger.ui.ChatMediaView
import com.example.pqcmessenger.media.ChatAttachment
import android.graphics.Color
import android.graphics.Rect
import android.os.Bundle
import android.text.InputFilter
import android.text.InputType
import android.view.WindowManager
import android.view.Gravity
import com.example.pqcmessenger.ui.ChatDesign
import com.example.pqcmessenger.ui.PqcDesign
import com.example.pqcmessenger.ui.MailDisplayRow
import com.example.pqcmessenger.ui.lastLineFullyVisible
import android.widget.*
import com.example.pqcmessenger.crypto.*
import java.util.UUID
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.withLock

/** Foreground synchronization. No message bodies in Intent or saved state. */
class MailActivity : Activity() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var worker: Job? = null
    private lateinit var heading: ChatDesign.Header
    private lateinit var status: TextView
    private lateinit var transcript: LinearLayout
    private lateinit var scroll: ScrollView
    private lateinit var input: EditText
    private lateinit var send: Button
    private lateinit var attachments: AttachmentPanel
    private lateinit var fileViewer: ChatFileViewer
    private lateinit var mediaPermissions: MediaPermissionPanel
    private var receiptsReady = false
    private var active: MailStore? = null
    private var syncNow: MailSync? = null
    private val ends = mutableMapOf<String,TextView>()
    private val captured = mutableSetOf<String>()
    private var rendered = emptyList<MailDisplayRow>()
    private val inlineMedia = ChatMediaView(this,scope)
    private var displayedFiles = emptyList<ChatAttachment>()
    private var displayedSeq = emptyList<Long>()
    private var fileOffset = 0
    private var drawnOffset = -1
    private var hasEarlier = false
    private fun changePage(offset: Int) {
        fileOffset = offset.coerceAtLeast(0)
        refreshTranscript()
    }

    private var mediaWatch: Job? = null

    private fun refreshTranscript() {
        val store = active ?: return
        scope.launch {
            try { show(store) }
            catch (e: CancellationException) { throw e }
            catch (_: Exception) { if (active === store) status.text = "Suhbatni yangilab bo‘lmadi" }
        }
    }

    private fun clearInline() {
        mediaWatch?.cancel()
        mediaWatch = null
        fileOffset = 0
        drawnOffset = -1
        inlineMedia.clear()
        displayedFiles = emptyList()
        displayedSeq = emptyList()
    }
    private val contact by lazy { UUID.fromString(intent.getStringExtra("peer")) }
    private var epoch = 0
    private var render = 0
    private var submitting = false

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        window.statusBarColor = getColor(R.color.pqc_background)
        window.navigationBarColor = getColor(R.color.pqc_background)
        val pad = PqcDesign.dp(this, 12)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad,pad,pad,pad)
            setBackgroundColor(getColor(R.color.pqc_background))
        }
        fun line(size: Float) = TextView(this).apply {
            textSize = size
            isSaveEnabled = false
            setTextColor(getColor(R.color.pqc_text_secondary))
            setPadding(0,pad/2,0,pad/2)
        }
        heading = ChatDesign.header(root, "Internet suhbati", "Kontakt tekshirilmoqda…") { finish() }
        status = line(14f).apply { setTextColor(Color.rgb(94,234,212)) }
        root.addView(status)
        transcript = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            isSaveEnabled = false
            setPadding(0, pad, 0, pad)
        }
        scroll = ScrollView(this).apply {
            isFillViewport = true
            addView(transcript)
        }
        root.addView(scroll, LinearLayout.LayoutParams(-1,0,1f))
        val bar = LinearLayout(this).apply { gravity = Gravity.BOTTOM }
        input = EditText(this).apply {
            hint = "Xabar yozing"
            setTextColor(Color.WHITE)
            setHintTextColor(Color.LTGRAY)
            isSaveEnabled = false
            filters = arrayOf(InputFilter.LengthFilter(4096))
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        }
        attachments = AttachmentPanel(this, scope, root, bar)
        bar.addView(input, LinearLayout.LayoutParams(0,-2,1f))
        send = Button(this).apply { text = "Yuborish"; isEnabled = false }
        bar.addView(send)
        root.addView(bar)
        ChatDesign.composer(input, send)
        mediaPermissions = MediaPermissionPanel(this,scope)
        fileViewer = ChatFileViewer(this,scope)
        attachments.onTransfer = { changePage(0) }
        mediaPermissions.onTransfer = { changePage(0) }
        scroll.setOnScrollChangeListener { _, _, _, _, _ -> scheduleView() }
        scroll.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> scheduleView() }
        setContentView(root)
    }

    private suspend fun show(store: MailStore) {
        val version = ++render
        val rows = withContext(Dispatchers.IO) { store.history() }
        val seq = rows.map { it.sequence }
        val offset = fileOffset
        val page = try {
            withContext(Dispatchers.IO) { store.media().chatFiles(seq.lastOrNull() ?: 0L,offset) }
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) {
            if (active === store && version == render)
                Toast.makeText(this@MailActivity,"Chat fayllari ochilmadi",Toast.LENGTH_SHORT).show()
            emptyList<ChatAttachment>()
        }
        val files = page.takeLast(16)
        val older = page.size > 16
        val moved = offset != drawnOffset
        if (version != render || active !== store) return
        val bottom = !scroll.canScrollVertically(1) || (rendered.isEmpty() && displayedFiles.isEmpty())
        val next = rows.map { row ->
            MailDisplayRow(row.incoming, row.label, row.text, row.seen)
        }
        // Keep the existing views when history is unchanged, avoiding scroll jumps.
        if (moved || older != hasEarlier || rendered != next || displayedFiles != files || displayedSeq != seq || transcript.childCount == 0) {
            ends.clear()
            transcript.removeAllViews()
            if (next.isEmpty() && files.isEmpty()) ChatDesign.empty(transcript, "Hozircha xabar yo‘q")
            drawnOffset = offset
            hasEarlier = older
            fun pageButton(title: String, target: Int) {
                transcript.addView(Button(this@MailActivity).apply {
                    ChatDesign.secondaryButton(this)
                    text = title
                    isAllCaps = false
                    setOnClickListener { changePage(target) }
                }, -1,-2)
            }
            if (older) pageButton("Avvalgi media xabarlari",offset+16)
            if (offset > 0) pageButton("Oxirgi xabarlarga qaytish",0)
            displayedFiles = files
            displayedSeq = seq
            inlineMedia.draw(store,transcript,files,seq,{ index ->
                val row = next[index]
                val body = ChatDesign.bubble(transcript, row.text, row.outgoing, row.label, row.seen)
                row.receiptId?.let { ends[it] = body }
            },fileViewer::openChat,scroll)
            if (offset > 0) pageButton("Keyingi media xabarlari",offset-16)
            rendered = next
        }
        scroll.post {
            if (version == render) {
                if (moved && offset > 0) scroll.scrollTo(0,0)
                else if (bottom || moved) scroll.fullScroll(ScrollView.FOCUS_DOWN)
                scheduleView()
            }
        }
    }

    private val observe = Runnable { captureVisible() }
    private fun scheduleView() {
        transcript.removeCallbacks(observe)
        if (receiptsReady && active != null) transcript.postDelayed(observe, 450L)
    }

    private fun captureVisible() {
        val store = active ?: return
        if (!receiptsReady || !hasWindowFocus() || !transcript.isShown ||
            !lifecycleVisible || isFinishing) return
        if (transcript.isLayoutRequested || scroll.isLayoutRequested) return
        val ids = ends.filter { (id, body) ->
            if (id in captured || !body.isShown || body.isLayoutRequested || body.text.isEmpty()) {
                false
            } else {
                val rect = Rect()
                val layout = body.layout
                if (layout == null || layout.lineCount == 0 || !body.getLocalVisibleRect(rect)) {
                    false
                } else {
                    val line = layout.getLineForOffset(body.text.length - 1)
                    lastLineFullyVisible(rect.top, rect.bottom,
                        layout.getLineTop(line) + body.totalPaddingTop,
                        layout.getLineBottom(line) + body.totalPaddingTop)
                }
            }
        }.keys.toSet()
        if (ids.isEmpty()) return
        captured.addAll(ids)
        scope.launch {
            try {
                withContext(Dispatchers.IO) { store.viewed(ids) }
                syncNow?.notifySend()
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) {
                captured.removeAll(ids)
                status.text = "Ko‘rildi tasdig‘i saqlanmadi"
            }
        }
    }

    private var lifecycleVisible = false
    override fun onResume() {
        super.onResume()
        lifecycleVisible = true
        scheduleView()
    }

    override fun onPause() {
        inlineMedia.stopPlayback()
        lifecycleVisible = false
        transcript.removeCallbacks(observe)
        super.onPause()
    }

    override fun onWindowFocusChanged(focused: Boolean) {
        super.onWindowFocusChanged(focused)
        if (focused && ::transcript.isInitialized) scheduleView()
    }

    override fun onStart() {
        super.onStart()
        val generation = ++epoch
        MailJobs.enter(applicationContext, contact)
        status.text = "Tarix ochilmoqda…"
        worker = scope.launch {
            try {
                MailJobs.track(contact,currentCoroutineContext().job)
                val store = withContext(Dispatchers.IO) {
                    val app = applicationContext
                    val pin = AndroidIdentityVault.open(app).snapshot(UUID.fromString(intent.getStringExtra("peer")))
                    check(pin.peer == intent.getStringExtra("identity") && pin.revision == intent.getLongExtra("revision",-1))
                    MailStore(app, pin)
                }
                val alias = withContext(Dispatchers.IO) { AddressBook(applicationContext).name(store.pin) }
                heading.identity(alias.ifEmpty { "Internet suhbati" }, "Kontakt · " + DeviceId.short(store.pin.peer))
                MailJobs.lock(contact).withLock {
                    val sync = MailSync(store)
                    active = store
                    syncNow = sync
                    val automatic = withContext(Dispatchers.IO) {
                        val app = applicationContext
                        ChatDefaults.enable(
                            background = { MailJobs.enabled(app,store.pin) || MailJobs.configure(app,store.pin,true) },
                            receipts = {
                                if (!store.shareRead()) store.shareRead(true)
                                store.shareRead()
                            }
                        )
                    }
                    if (generation != epoch) return@withLock
                    receiptsReady = automatic.receipts
                    if (!automatic.background || !automatic.receipts) {
                        val message = listOfNotNull(
                            if (!automatic.background) "Fon rejimi yoqilmadi (12 tagacha kontakt)." else null,
                            if (!automatic.receipts) "Ko‘rildi tasdig‘i yoqilmadi." else null
                        ).joinToString(" ")
                        Toast.makeText(this@MailActivity,message,Toast.LENGTH_LONG).show()
                    }
                    show(store)
                    attachments.bind(store.pin)
                    mediaPermissions.bind(store)
                    fileViewer.bind(store)
                    mediaWatch = scope.launch {
                        while (isActive && generation == epoch) {
                            delay(30_000L)
                            if (lifecycleVisible)
                                refreshTranscript()
                        }
                    }
                    send.isEnabled = !submitting
                    send.setOnClickListener {
                        if (submitting) return@setOnClickListener
                        val message = input.text.toString()
                        submitting = true
                        send.isEnabled = false
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { store.enqueue(message) }
                                if (input.text.toString() == message) input.text.clear()
                                sync.notifySend()
                                if (generation == epoch) show(store)
                            } catch (e: CancellationException) {
                                throw e
                            } catch (_: IllegalArgumentException) {
                                input.error = "1–4096 bayt matn kerak yoki navbat to‘la"
                            } catch (_: Exception) {
                                status.text = "Saqlashda xato • Tarixni tekshiring"
                            } finally {
                                submitting = false
                                send.isEnabled = worker?.isActive == true
                            }
                        }
                    }
                    withContext(Dispatchers.IO) {
                        sync.run(status = { value ->
                            withContext(Dispatchers.Main) { status.text = value }
                        }, refresh = { withContext(Dispatchers.Main) { show(store) } })
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                status.text = "Sinxronlash to‘xtadi • Kontakt yoki xabarni tekshirib bo‘lmadi"
            } finally {
                if (generation == epoch) {
                    receiptsReady = false
                    transcript.removeCallbacks(observe)
                    send.isEnabled = false
                    mediaPermissions.unbind()
                    fileViewer.unbind()
                    clearInline()
                    attachments.unbind()
                    if (!currentCoroutineContext().isActive) {
                        ends.clear()
                        rendered = emptyList()
                        transcript.removeCallbacks(observe)
                        transcript.removeAllViews()
                        finish()
                    }
                }
            }
        }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (!attachments.result(requestCode, resultCode, data)) {
            super.onActivityResult(requestCode, resultCode, data)
        }
    }

    override fun onStop() {
        mediaPermissions.unbind()
        fileViewer.unbind()
        clearInline()
        attachments.unbind()
        epoch++
        render++
        active = null
        syncNow = null
        ends.clear()
        captured.clear()
        rendered = emptyList()
        transcript.removeCallbacks(observe)
        receiptsReady = false
        worker?.cancel()
        MailJobs.leave(contact)
        send.isEnabled = false
        send.setOnClickListener(null)
        transcript.removeAllViews()
        super.onStop()
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
