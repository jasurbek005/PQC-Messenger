package com.example.pqcmessenger

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import java.text.DateFormat
import java.util.Date
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.text.InputFilter
import android.text.InputType
import android.view.Gravity
import android.view.TextureView
import android.view.WindowManager
import android.widget.*
import com.example.pqcmessenger.crypto.*
import com.example.pqcmessenger.lan.Scanner
import kotlinx.coroutines.*

/** Foreground-only conversation. No relay credential or transcript in saved state. */
class LanChatActivity : Activity() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val ink = Color.rgb(16, 24, 39)
    private val mint = Color.rgb(94, 234, 212)
    private var scanner: Scanner? = null
    private var session: Job? = null
    private var pending: IdentityVault.Pin? = null
    private var loading: Job? = null
    private lateinit var root: LinearLayout

    private fun dp(n: Int) = (resources.displayMetrics.density * n).toInt()

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        contacts()
    }

    private fun page(title: String) {
        scanner?.close()
        scanner = null
        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ink)
            setPadding(dp(16), dp(16), dp(16), dp(10))
        }
        setContentView(root)
        label(title).apply { textSize = 22f; setTypeface(null, Typeface.BOLD) }
    }

    private fun label(value: String, parent: LinearLayout = root) = TextView(this).apply {
        text = value
        textSize = 15f
        setTextColor(Color.WHITE)
        setPadding(0, dp(6), 0, dp(6))
        parent.addView(this)
    }

    private fun button(title: String, parent: LinearLayout = root, action: () -> Unit) =
        Button(this).apply {
            text = title
            setAllCaps(false)
            setOnClickListener { action() }
            parent.addView(this, -1, -2)
        }

    private fun contacts() {
        loading?.cancel()
        page("Tasdiqlangan kontaktlar")
        loading = scope.launch {
            val peers = try {
                withContext(Dispatchers.IO) {
                    val vault = AndroidIdentityVault.open(applicationContext)
                    vault.openOrProvision()
                    vault.trustedPeers()
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                label("Kalit omborini ochib bo‘lmadi.")
                button("Yopish") { finish() }
                return@launch
            }
            if (peers.isEmpty()) {
                label("Avval ikkala telefonda ham bir-biringizning QR kodingizni tasdiqlang.")
                button("QR orqali juftlash") {
                    startActivity(Intent(this@LanChatActivity, PairingActivity::class.java))
                    finish()
                }
                return@launch
            }
            label("Suhbatdoshning kalit izini tanlang. Har bir kontakt uchun oxirgi 100 xabar telefonda shifrlab saqlanadi.")
            val list = LinearLayout(this@LanChatActivity).apply { orientation = LinearLayout.VERTICAL }
            root.addView(ScrollView(this@LanChatActivity).apply { addView(list) }, -1, -1)
            for (pin in peers) {
                val grouped = pin.peer.uppercase().chunked(16).joinToString("\n") {
                    it.chunked(4).joinToString(" ")
                }
                button(grouped, list) { history(pin) }.apply { typeface = Typeface.MONOSPACE }
            }
        }
    }

    private fun history(pin: IdentityVault.Pin, clear: Boolean = false) {
        loading?.cancel()
        page("Tarix  •  " + pin.peer.take(16).uppercase())
        val notice = label("Tarix ochilmoqda…")
        loading = scope.launch {
            val entries = try {
                withContext(Dispatchers.IO) {
                    val archive = AndroidLanHistory.open(applicationContext, pin)
                    if (clear) archive.clear()
                    archive.load()
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                notice.text = "Tarixni tekshirib bo‘lmadi. Ulanish to‘xtatildi."
                if (!clear) clearButton(pin)
                button("Kontaktlar") { contacts() }
                return@launch
            }
            notice.text = if (entries.isEmpty()) "Hozircha xabar yo‘q"
                else "Oxirgi ${entries.size} xabar • Yetkazish tasdig‘i yo‘q"
            val feed = LinearLayout(this@LanChatActivity).apply { orientation = LinearLayout.VERTICAL }
            val scroll = ScrollView(this@LanChatActivity).apply { addView(feed) }
            root.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
            val format = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT)
            for (entry in entries) {
                val who = if (entry.outgoing) "Men" else "Kontakt"
                label(who + "  •  " + format.format(Date(entry.time)), feed).apply {
                    setTextColor(mint)
                    textSize = 12f
                }
                label(entry.text, feed)
            }
            scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
            button("LAN suhbatni boshlash") { choose(pin) }
            if (entries.isNotEmpty()) clearButton(pin)
            button("Kontaktlar") { contacts() }
        }
    }

    private fun clearButton(pin: IdentityVault.Pin) {
        button("Tarixni tozalash") {
            AlertDialog.Builder(this)
                .setTitle("Ushbu kontaktdagi yozishmalar o‘chirilsinmi?")
                .setMessage("Faqat shu telefondagi tarix o‘chadi. Uni qaytarib bo‘lmaydi.")
                .setNegativeButton("Bekor qilish", null)
                .setPositiveButton("O‘chirish") { _, _ -> history(pin, clear = true) }
                .show()
        }
    }

    private fun choose(pin: IdentityVault.Pin) {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            scan(pin)
        } else {
            pending = pin
            requestPermissions(arrayOf(Manifest.permission.CAMERA), 8)
        }
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        if (code != 8) return
        val pin = pending ?: return
        pending = null
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) scan(pin)
        else Toast.makeText(this, "Kameraga ruxsat kerak", Toast.LENGTH_SHORT).show()
    }

    private fun scan(pin: IdentityVault.Pin) {
        page("LAN serveriga ulanish")
        label("Ikkala telefonda kompyuterdagi bir xil PQCH1 kodini skanerlang.")
        val preview = TextureView(this)
        root.addView(preview, LinearLayout.LayoutParams(-1, 0, 1f))
        button("Ortga") { history(pin) }
        scanner = Scanner(this, preview) { code ->
            if (code == null || !code.startsWith("PQCH1|") || code.length > 160) {
                page(if (code == null) "Kamera ochilmadi" else "LAN serverining QR kodi kerak")
                button("Qayta skanerlash") { scan(pin) }
            } else connect(pin, code)
        }
    }

    private fun connect(pin: IdentityVault.Pin, code: String) {
        page("LAN  •  " + pin.peer.take(16).uppercase())
        val status = label("Ulanmoqda • Ikkinchi telefonni kuting")
        val feed = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val scroll = ScrollView(this).apply { addView(feed) }
        root.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        val row = LinearLayout(this)
        root.addView(row, -1, -2)
        val input = EditText(this).apply {
            isEnabled = false
            isSaveEnabled = false
            hint = "Xabar yozing"
            setTextColor(Color.WHITE)
            setHintTextColor(Color.LTGRAY)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            filters = arrayOf(InputFilter.LengthFilter(LanChat.MAX_TEXT_BYTES))
        }
        row.addView(input, LinearLayout.LayoutParams(0, -2, 1f))
        val send = button("Yuborish", row) {}.apply {
            layoutParams = LinearLayout.LayoutParams(-2, -2)
            isEnabled = false
        }
        button("Suhbatni yopish") { disconnect() }

        fun bubble(text: String, mine: Boolean) {
            if (feed.childCount >= LanHistory.LIMIT) feed.removeViewAt(0)
            label(text, feed).apply {
                background = GradientDrawable().apply {
                    cornerRadius = dp(14).toFloat()
                    setColor(if (mine) Color.rgb(17, 94, 89) else Color.rgb(45, 59, 80))
                }
                maxWidth = (resources.displayMetrics.widthPixels * .78).toInt()
                setPadding(dp(12), dp(9), dp(12), dp(9))
                layoutParams = LinearLayout.LayoutParams(-2, -2).apply {
                    gravity = if (mine) Gravity.END else Gravity.START
                    bottomMargin = dp(7)
                }
            }
            scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
        }

        session = scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    AndroidIdentityVault.open(applicationContext).requireCurrent(pin)
                    val archive = AndroidLanHistory.open(applicationContext, pin)
                    suspend fun record(bytes: ByteArray, mine: Boolean) {
                        val text = LanChat.receive(bytes)
                        try {
                            archive.append(mine, text)
                        } catch (e: Exception) {
                            throw HistoryFailure(e)
                        }
                        withContext(Dispatchers.Main) { bubble(text, mine) }
                    }
                    val link = AndroidHandshake.lan(applicationContext, pin, LanChat.role(pin))
                    link.run(code, onReady = {
                        withContext(Dispatchers.Main) {
                            status.text = "Shifrlangan • Yetkazish tasdig‘i yo‘q"
                            status.setTextColor(mint)
                            input.isEnabled = true
                            send.isEnabled = true
                            send.setOnClickListener {
                                val text = input.text.toString()
                                if (LanChat.send(link, text)) {
                                    input.text.clear()
                                } else input.error = "Navbat band yoki matn yaroqsiz (1–4096 bayt)"
                            }
                        }
                    }, onMessage = { record(it, false) }, onQueued = { record(it, true) })
                }
            } catch (_: HistoryFailure) {
                status.text = "Tarixga yozilmadi. Xabar uzatilgan bo‘lishi mumkin."
            } catch (_: TimeoutCancellationException) {
                status.text = "Ulanish vaqti tugadi"
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                status.text = "Aloqa uzildi yoki tekshiruvdan o‘tmadi"
            } finally {
                send.isEnabled = false
                send.setOnClickListener(null)
                input.isEnabled = false
                status.setTextColor(Color.LTGRAY)
            }
        }
    }

    private class HistoryFailure(cause: Exception) : Exception(cause)

    private fun disconnect() {
        session?.cancel()
        session = null
        page("Suhbat yopildi")
        label("Yangi ulanish uchun LAN serverini qayta ishga tushiring.")
        button("Kontaktlar") { contacts() }
        button("Bosh sahifa") { finish() }
    }

    override fun onPause() {
        if (scanner != null) contacts()
        super.onPause()
    }

    override fun onStop() {
        if (session != null) disconnect()
        super.onStop()
    }

    override fun onDestroy() {
        scanner?.close()
        scope.cancel()
        super.onDestroy()
    }
}
