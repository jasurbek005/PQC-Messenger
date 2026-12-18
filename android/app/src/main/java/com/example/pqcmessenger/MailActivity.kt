package com.example.pqcmessenger

import android.app.Activity
import android.graphics.Color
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
    private lateinit var status: TextView
    private lateinit var transcript: TextView
    private lateinit var scroll: ScrollView
    private lateinit var input: EditText
    private lateinit var send: Button
    private lateinit var background: CheckBox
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
        root.addView(line(21f).apply {
            text = "Internet  •  " + DeviceId.short(intent.getStringExtra("identity").orEmpty())
        })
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
        root.addView(line(12f).apply { text = "Fon rejimida xabarlar kechikishi mumkin. Serverda 7 kungacha saqlanadi." })
        setContentView(root)
    }

    private suspend fun show(store: MailStore) {
        val version = ++render
        val rows = withContext(Dispatchers.IO) { store.history() }
        if (version != render) return
        transcript.text = rows.joinToString("\n\n").ifEmpty { "Hozircha xabar yo‘q" }
        scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
    }

    override fun onStart() {
        super.onStart()
        val generation = ++epoch
        MailJobs.enter(applicationContext, contact)
        status.text = "Tarix ochilmoqda…"
        worker = scope.launch {
            try {
                val store = withContext(Dispatchers.IO) {
                    val app = applicationContext
                    val pin = AndroidIdentityVault.open(app).snapshot(UUID.fromString(intent.getStringExtra("peer")))
                    check(pin.peer == intent.getStringExtra("identity") && pin.revision == intent.getLongExtra("revision",-1))
                    MailStore(app, pin)
                }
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
                    show(store)
                    val sync = MailSync(store)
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
                if (generation == epoch) send.isEnabled = false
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
