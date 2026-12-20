package com.example.pqcmessenger

import android.app.Activity
import android.content.Intent
import com.example.pqcmessenger.ui.AttachmentPanel
import com.example.pqcmessenger.ui.MediaPermissionPanel
import com.example.pqcmessenger.ui.MediaInboxPanel
import android.graphics.Color
import android.graphics.Rect
import android.os.Bundle
import android.text.InputFilter
import android.text.InputType
import android.view.WindowManager
import android.view.Gravity
import android.view.View
import com.example.pqcmessenger.ui.ChatDesign
import com.example.pqcmessenger.ui.PqcDesign
import com.example.pqcmessenger.ui.MailDisplayRow
import com.example.pqcmessenger.ui.lastLineFullyVisible
import android.widget.*
import com.example.pqcmessenger.crypto.*
import java.util.UUID
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.withLock
import android.Manifest
import android.content.pm.PackageManager
import android.os.Build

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
    private lateinit var mediaInbox: MediaInboxPanel
    private lateinit var mediaPermissions: MediaPermissionPanel
    private lateinit var background: CheckBox
    private lateinit var read: CheckBox
    private var active: MailStore? = null
    private var syncNow: MailSync? = null
    private val ends = mutableMapOf<String,TextView>()
    private val captured = mutableSetOf<String>()
    private var rendered = emptyList<MailDisplayRow>()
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
        val settings = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
            isSaveEnabled = false
            setBackgroundResource(R.drawable.pqc_surface)
            setPadding(pad, pad/2, pad, pad/2)
        }
        val settingsButton = Button(this).apply {
            text = "Suhbat sozlamalari"
            ChatDesign.secondaryButton(this)
            setOnClickListener {
                val expanded = settings.visibility != View.VISIBLE
                settings.visibility = if (expanded) View.VISIBLE else View.GONE
                text = if (expanded) "Sozlamalarni yopish" else "Suhbat sozlamalari"
                scheduleView()
            }
        }
        root.addView(settingsButton, LinearLayout.LayoutParams(-1,-2))
        root.addView(settings, LinearLayout.LayoutParams(-1,-2))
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
        background = CheckBox(this).apply {
            text = "Fonda xabar olish va yuborish"
            setTextColor(Color.WHITE)
            isEnabled = false
            isSaveEnabled = false
        }
        settings.addView(background)
        read = CheckBox(this).apply {
            text = "Ko‘rildi tasdig‘ini yuborish"
            setTextColor(Color.WHITE)
            isSaveEnabled = false
            isEnabled = false
        }
        settings.addView(read)
        mediaPermissions = MediaPermissionPanel(this,scope,settings)
        mediaInbox = MediaInboxPanel(this,scope,settings)
        scroll.setOnScrollChangeListener { _, _, _, _, _ -> scheduleView() }
        scroll.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> scheduleView() }
        settings.addView(line(12f).apply { text = "Fon rejimida xabarlar kechikishi mumkin. Serverda 7 kungacha saqlanadi." })
        setContentView(root)
    }

    private suspend fun show(store: MailStore) {
        val version = ++render
        val rows = withContext(Dispatchers.IO) { store.history() }
        if (version != render) return
        val bottom = !scroll.canScrollVertically(1) || rendered.isEmpty()
        val next = rows.map { row ->
            MailDisplayRow(row.incoming, row.label, row.text, row.seen)
        }
        // Keep the existing views when history is unchanged, avoiding scroll jumps.
        if (rendered != next || transcript.childCount == 0) {
            ends.clear()
            transcript.removeAllViews()
            if (next.isEmpty()) ChatDesign.empty(transcript, "Hozircha xabar yo‘q")
            for (row in next) {
                val body = ChatDesign.bubble(transcript, row.text, row.outgoing, row.label, row.seen)
                row.receiptId?.let { ends[it] = body }
            }
            rendered = next
        }
        scroll.post {
            if (version == render) {
                if (bottom) scroll.fullScroll(ScrollView.FOCUS_DOWN)
                scheduleView()
            }
        }
    }

    private val observe = Runnable { captureVisible() }
    private fun scheduleView() {
        transcript.removeCallbacks(observe)
        if (read.isChecked && active != null) transcript.postDelayed(observe, 450L)
    }

    private fun captureVisible() {
        val store = active ?: return
        if (!read.isEnabled || !read.isChecked || !hasWindowFocus() || !transcript.isShown ||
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
        lifecycleVisible = false
        transcript.removeCallbacks(observe)
        super.onPause()
    }

    override fun onWindowFocusChanged(focused: Boolean) {
        super.onWindowFocusChanged(focused)
        if (focused && ::read.isInitialized) scheduleView()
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
                background.isChecked = MailJobs.enabled(applicationContext,store.pin)
                background.isEnabled = true
                background.setOnClickListener {
                    val enable = background.isChecked
                    val saved = runCatching {
                        MailJobs.configure(applicationContext,store.pin,enable)
                    }.getOrDefault(false)
                    if (!saved) {
                        background.isChecked = !enable
                        Toast.makeText(this@MailActivity,
                            "Fon sozlamasi saqlanmadi. Eng ko‘pi 12 ta kontakt.",Toast.LENGTH_LONG).show()
                    } else if (enable && Build.VERSION.SDK_INT >= 33 &&
                        checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                        requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS),131)
                    }
                }
                MailJobs.lock(contact).withLock {
                    val sync = MailSync(store)
                    active = store
                    syncNow = sync
                    read.isChecked = withContext(Dispatchers.IO) { store.shareRead() }
                    read.isEnabled = true
                    read.setOnClickListener {
                        val enabled = read.isChecked
                        read.isEnabled = false
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { store.shareRead(enabled) }
                                if (generation == epoch) {
                                    captured.clear()
                                    show(store)
                                }
                            } catch (e: CancellationException) { throw e }
                            catch (_: Exception) {
                                if (generation == epoch) {
                                    read.isChecked = !enabled
                                    status.text = "Sozlamani saqlab bo‘lmadi"
                                }
                            } finally {
                                if (generation == epoch) {
                                    read.isEnabled = true
                                    scheduleView()
                                }
                            }
                        }
                    }
                    show(store)
                    attachments.bind(store.pin)
                    mediaPermissions.bind(store)
                    mediaInbox.bind(store)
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
                    send.isEnabled = false
                    mediaPermissions.unbind()
                    mediaInbox.unbind()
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

    override fun onRequestPermissionsResult(code: Int, names: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code,names,results)
        if (code == 131 && results.firstOrNull() != PackageManager.PERMISSION_GRANTED) {
            Toast.makeText(this,"Fon rejimi saqlanadi. Bildirishnoma ko‘rsatilmaydi.",Toast.LENGTH_LONG).show()
        }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (!attachments.result(requestCode, resultCode, data)) {
            super.onActivityResult(requestCode, resultCode, data)
        }
    }

    override fun onStop() {
        mediaPermissions.unbind()
        mediaInbox.unbind()
        attachments.unbind()
        epoch++
        render++
        active = null
        syncNow = null
        ends.clear()
        captured.clear()
        rendered = emptyList()
        transcript.removeCallbacks(observe)
        read.isEnabled = false
        read.setOnClickListener(null)
        worker?.cancel()
        MailJobs.leave(contact)
        background.isEnabled = false
        background.setOnClickListener(null)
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
