package com.example.pqcmessenger

import android.app.Activity
import android.graphics.Color
import android.graphics.Rect
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.os.Bundle
import android.text.InputFilter
import android.text.InputType
import android.view.WindowManager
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
    private lateinit var heading: TextView
    private lateinit var status: TextView
    private lateinit var transcript: TextView
    private lateinit var scroll: ScrollView
    private lateinit var input: EditText
    private lateinit var send: Button
    private lateinit var background: CheckBox
    private lateinit var read: CheckBox
    private var active: MailStore? = null
    private var syncNow: MailSync? = null
    private val ends = mutableMapOf<String,Int>()
    private val captured = mutableSetOf<String>()
    private var newest = ""
    private val contact by lazy { UUID.fromString(intent.getStringExtra("peer")) }
    private var epoch = 0
    private var render = 0
    private var submitting = false

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val pad = (16 * resources.displayMetrics.density).toInt()
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad,pad,pad,pad)
            setBackgroundColor(Color.rgb(16,24,39))
        }
        fun line(size: Float) = TextView(this).apply {
            textSize = size
            isSaveEnabled = false
            setTextColor(Color.WHITE)
            setPadding(0,pad/2,0,pad/2)
        }
        heading = line(21f)
        root.addView(heading)
        status = line(14f).apply { setTextColor(Color.rgb(94,234,212)) }
        root.addView(status)
        transcript = line(16f)
        scroll = ScrollView(this).apply { addView(transcript) }
        root.addView(scroll, LinearLayout.LayoutParams(-1,0,1f))
        val bar = LinearLayout(this)
        input = EditText(this).apply {
            hint = "Xabar yozing"
            setTextColor(Color.WHITE)
            setHintTextColor(Color.LTGRAY)
            isSaveEnabled = false
            filters = arrayOf(InputFilter.LengthFilter(4096))
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        }
        bar.addView(input, LinearLayout.LayoutParams(0,-2,1f))
        send = Button(this).apply { text = "Yuborish"; isEnabled = false }
        bar.addView(send)
        root.addView(bar)
        background = CheckBox(this).apply {
            text = "Fonda xabar olish va yuborish"
            setTextColor(Color.WHITE)
            isEnabled = false
            isSaveEnabled = false
        }
        root.addView(background)
        read = CheckBox(this).apply {
            text = "Ko‘rildi tasdig‘ini yuborish"
            setTextColor(Color.WHITE)
            isSaveEnabled = false
            isEnabled = false
        }
        root.addView(read)
        scroll.setOnScrollChangeListener { _, _, _, _, _ -> scheduleView() }
        root.addView(line(12f).apply { text = "Fon rejimida xabarlar kechikishi mumkin. Serverda 7 kungacha saqlanadi." })
        setContentView(root)
    }

    private suspend fun show(store: MailStore) {
        val version = ++render
        val rows = withContext(Dispatchers.IO) { store.history() }
        if (version != render) return
        val bottom = !scroll.canScrollVertically(1) || newest.isEmpty()
        val content = SpannableStringBuilder()
        ends.clear()
        for (row in rows) {
            if (content.isNotEmpty()) content.append("\n\n")
            val start = content.length
            content.append(row.label)
            if (row.seen) content.setSpan(ForegroundColorSpan(Color.rgb(101,190,255)),
                start, content.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            content.append("  •  ").append(row.text)
            row.incoming?.let { ends[it] = content.length - 1 }
        }
        newest = rows.lastOrNull()?.label.orEmpty()
        if (content.isEmpty()) content.append("Hozircha xabar yo‘q")
        if (transcript.text.toString() != content.toString()) transcript.text = content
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
        val rect = Rect()
        val layout = transcript.layout ?: return
        if (!transcript.getLocalVisibleRect(rect)) return
        val ids = ends.filter { (id, offset) ->
            val line = layout.getLineForOffset(offset)
            id !in captured && layout.getLineTop(line) + transcript.totalPaddingTop >= rect.top &&
                layout.getLineBottom(line) + transcript.totalPaddingTop <= rect.bottom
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
                heading.text = alias.ifEmpty { "Internet" } + "  •  " + DeviceId.short(store.pin.peer)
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
                    if (!currentCoroutineContext().isActive) {
                        transcript.text = ""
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

    override fun onStop() {
        epoch++
        render++
        active = null
        syncNow = null
        ends.clear()
        captured.clear()
        newest = ""
        read.isEnabled = false
        read.setOnClickListener(null)
        worker?.cancel()
        MailJobs.leave(contact)
        background.isEnabled = false
        background.setOnClickListener(null)
        send.isEnabled = false
        send.setOnClickListener(null)
        transcript.text = ""
        super.onStop()
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
