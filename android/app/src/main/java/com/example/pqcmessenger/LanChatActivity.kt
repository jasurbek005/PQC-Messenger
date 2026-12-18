package com.example.pqcmessenger

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import com.example.pqcmessenger.lan.InternetRelay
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
    private var homeOpening = false
    private lateinit var root: LinearLayout

    private fun dp(n: Int) = (resources.displayMetrics.density * n).toInt()

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val ticket = intent.getStringExtra("ticket")
        intent.removeExtra("ticket")
        val service = intent.getStringExtra("mailService")
        intent.removeExtra("mailService")
        val homePeer = intent.getStringExtra("homePeer")
        if (saved == null && ticket == null && homePeer != null) {
            openFromHome(homePeer)
        } else if (saved != null || ticket == null) contacts() else {
            page("Kontakt tekshirilmoqda…")
            loading = scope.launch {
                try {
                    val pin = withContext(Dispatchers.IO) {
                        val id = java.util.UUID.fromString(intent.getStringExtra("peer"))
                        AndroidIdentityVault.open(applicationContext).snapshot(id)
                    }
                    check(pin.peer == intent.getStringExtra("identity"))
                    check(pin.revision == intent.getLongExtra("revision", -1))
                    if (service == null) connect(pin, ticket)
                    else {
                        page("Doimiy suhbat ochilmoqda…")
                        label("Ikkala telefonda ham tasdiqlang.")
                        withContext(Dispatchers.IO) {
                            val app = applicationContext
                            val store = MailStore(app, pin)
                            AndroidHandshake.lan(app, pin, LanChat.role(pin))
                                .pairMailbox(ticket, service, prepare = {
                                    val offer = store.offer(service)
                                    try {
                                        MailSync(store).registerBeforeSharing(service)
                                        offer
                                    } catch (failure: Throwable) {
                                        offer.fill(0)
                                        throw failure
                                    }
                                }, accept = { store.accept(service, it) })
                        }
                        openMail(pin)
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    page("Ulanish yakunlanmadi. Kontakt holatini tekshiring.")
                    button("Kontaktlar") { contacts() }
                }
            }
        }
    }

    // Home carries only a pinned locator. It is never itself proof of trust.
    private fun openFromHome(peer: String) {
        val expectedLocal = intent.getStringExtra("homeLocal")
        val expectedIdentity = intent.getStringExtra("homeIdentity")
        val expectedRevision = intent.getLongExtra("homeRevision", -1)
        intent.removeExtra("homePeer")
        intent.removeExtra("homeLocal")
        intent.removeExtra("homeIdentity")
        intent.removeExtra("homeRevision")
        homeOpening = true
        page("Kontakt tekshirilmoqda…")
        loading = scope.launch {
            try {
                val (pin, hasMail) = withContext(Dispatchers.IO) {
                    val app = applicationContext
                    val current = AndroidIdentityVault.open(app)
                        .snapshot(java.util.UUID.fromString(peer))
                    check(current.local == expectedLocal &&
                        current.peer == expectedIdentity && current.revision == expectedRevision)
                    current to (MailStore(app, current).service() != null)
                }
                // MailActivity and history paths still enforce the vault binding.
                homeOpening = false
                if (isFinishing || isDestroyed) return@launch
                if (hasMail) openMail(pin) else history(pin)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                homeOpening = false
                if (isFinishing || isDestroyed) return@launch
                Toast.makeText(this@LanChatActivity,
                    "Kontakt ochilmadi. Ishonch holatini tekshiring.", Toast.LENGTH_LONG).show()
                contacts()
            }
        }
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

    private val book by lazy { AddressBook(applicationContext) }

    private fun changeContact(item: AddressBook.Item, action: ContactPanel.Action, name: String) {
        loading?.cancel()
        page("Kontakt yangilanmoqda…")
        loading = scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    when (action) {
                        ContactPanel.Action.NAME -> book.rename(item,name)
                        ContactPanel.Action.UNBLOCK -> book.unblock(item)
                        ContactPanel.Action.BLOCK, ContactPanel.Action.REMOVE -> {
                            val deleting = action == ContactPanel.Action.REMOVE
                            if (deleting) book.beginRemoval(item) else book.block(item)
                            MailJobs.stopContact(applicationContext,item.pin)
                            if (deleting) book.finishRemoval(item.pin)
                        }
                    }
                }
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) {
                Toast.makeText(this@LanChatActivity,"Amal yakunlanmadi. Kontakt holatini tekshiring.",
                    Toast.LENGTH_LONG).show()
            }
            contacts()
        }
    }

    private fun contacts() {
        loading?.cancel()
        page("Kontaktlar")
        loading = scope.launch {
            val peers = try {
                withContext(Dispatchers.IO) {
                    book.list()
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                label("Kalit omborini ochib bo‘lmadi.")
                button("Yopish") { finish() }
                return@launch
            }
            button("Kontakt qo‘shish • ID yoki QR") {
                startActivity(Intent(this@LanChatActivity, PairingActivity::class.java))
                finish()
            }
            if (peers.isEmpty()) {
                label("Hozircha kontakt yo‘q.")
                return@launch
            }
            ContactPanel(this@LanChatActivity, peers, { history(it.pin) }, this@LanChatActivity::changeContact).attach(root)
        }
    }

    private fun openMail(pin: IdentityVault.Pin) {
        startActivity(Intent(this, MailActivity::class.java).apply {
            putExtra("peer", pin.contact.toString())
            putExtra("revision", pin.revision)
            putExtra("identity", pin.peer)
        })
        finish()
    }

    private fun history(pin: IdentityVault.Pin, clear: Boolean = false) {
        loading?.cancel()
        page("Eski chat tarixi  •  " + pin.peer.take(16).uppercase())
        val notice = label("Tarix ochilmoqda…")
        loading = scope.launch {
            val hasMail = try {
                withContext(Dispatchers.IO) { MailStore(applicationContext, pin).service() != null }
            } catch (e: CancellationException) { throw e } catch (_: Exception) { false }
            if (hasMail) button("Doimiy internet suhbati") { openMail(pin) }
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
            button("ID yoki QR orqali ulanish") {
                startActivity(Intent(this@LanChatActivity, PairingActivity::class.java))
                finish()
            }
            button("Eski PQCN1 xona kodi") {
                codeInput("PQCN1 taklifini kiriting", 200) { code ->
                    val host = runCatching { InternetRelay.host(code) }.getOrNull()
                    if (host == null) {
                        Toast.makeText(this@LanChatActivity, "Taklif kodi noto‘g‘ri", Toast.LENGTH_LONG).show()
                    } else {
                        AlertDialog.Builder(this@LanChatActivity)
                            .setTitle("Internet orqali ulanish")
                            .setMessage("Server manzilini tekshiring. Faqat tanish serverga ulaning.\n\n$host")
                            .setNegativeButton("Bekor qilish", null)
                            .setPositiveButton("Ulanish") { _, _ -> connect(pin, code) }.show()
                    }
                }
            }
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
        val mode = if (code.startsWith("PQCN1|")) "Internet" else "LAN"
        page("$mode  •  " + pin.peer.take(16).uppercase())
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
        label("Internetda yangi taklif yarating. LAN uchun serverni qayta ishga tushiring.")
        button("Kontaktlar") { contacts() }
        button("Bosh sahifa") { finish() }
    }

    override fun onPause() {
        if (scanner != null) contacts()
        super.onPause()
    }

    override fun onStop() {
        if (homeOpening) {
            homeOpening = false
            loading?.cancel()
            finish()
        }
        if (session != null) disconnect()
        super.onStop()
    }

    override fun onDestroy() {
        scanner?.close()
        scope.cancel()
        super.onDestroy()
    }
}
