package com.example.pqcmessenger

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import com.example.pqcmessenger.lan.InternetRelay
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.view.Gravity
import android.view.TextureView
import android.view.WindowManager
import android.widget.*
import com.example.pqcmessenger.crypto.*
import com.example.pqcmessenger.lan.Scanner
import kotlinx.coroutines.*

class PairingActivity : Activity() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val vault by lazy { AndroidIdentityVault.open(applicationContext) }
    private lateinit var key: ByteArray
    private lateinit var local: String
    companion object { private var server: String? = null }
    private lateinit var panel: LinearLayout
    private var attempt: Job? = null
    private var scanner: Scanner? = null
    private var interrupted = false

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        page("Qurilma kaliti ochilmoqda…")
        work({
            if (server == null) server = MailDisk.service(applicationContext)
            vault.openOrProvision()
        }) {
            key = it
            local = IdentityVault.fingerprint(key)
            home()
        }
    }

    private fun bitmap(text: String): Bitmap {
        return Bitmap.createBitmap(PeerQr.render(text), PeerQr.SIDE, PeerQr.SIDE, Bitmap.Config.RGB_565)
    }

    private fun <T> work(task: () -> T, done: (T) -> Unit) {
        scope.launch {
            try {
                done(withContext(Dispatchers.IO) { task() })
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                page("Amal bajarilmadi")
                label("Kalit ombori, QR ma’lumotlari yoki kontaktga ishonch holatini tekshiring.")
                button("Yopish") { finish() }
            }
        }
    }

    private fun page(title: String) {
        scanner?.close()
        scanner = null
        val pad = (18 * resources.displayMetrics.density).toInt()
        panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(pad, pad, pad, pad)
        }
        setContentView(ScrollView(this).apply {
            setBackgroundColor(Color.rgb(16, 24, 39))
            addView(panel)
        })
        label(title).apply { textSize = 22f; setTypeface(null, Typeface.BOLD) }
    }

    private fun label(value: String) = TextView(this).apply {
        text = value
        textSize = 15f
        setTextColor(Color.WHITE)
        gravity = Gravity.CENTER
        setPadding(0, 12, 0, 12)
        panel.addView(this)
    }

    private fun fingerprint(id: String) {
        label(id.uppercase().chunked(16).joinToString("\n") { it.chunked(4).joinToString(" ") })
            .apply { typeface = Typeface.MONOSPACE; setTextColor(Color.rgb(94, 234, 212)) }
    }

    private fun button(title: String, action: () -> Unit) {
        panel.addView(Button(this).apply {
            text = title
            setAllCaps(false)
            setOnClickListener { action() }
        }, -1, -2)
    }

    private fun home() {
        attempt?.cancel()
        attempt = null
        page("Mening ID raqamim")
        label(DeviceId.short(local)).apply { textSize = 25f; setTextIsSelectable(true) }
        label(server?.let { "Tanlangan server • " + InternetRelay.host(it) }
            ?: "Birinchi marta kompyuterdagi server QR kodini yoki tanishingizning taklifini skanerlang.")
        if (server == null) button("QR skanerlash") { requestScan() }
        button("Taklif yaratish • Mening QR kodim") { configured { meet(it, null) } }
        if (server != null) button("QR skanerlash") { requestScan() }
        button("ID orqali ulanish") {
            configured { service ->
                codeInput("Suhbatdosh ID raqami", 20) { input ->
                    val id = runCatching { DeviceId.normalize(input) }.getOrNull()
                    if (id == null || local.startsWith(id)) notice("Boshqa qurilmaning ID sini kiriting")
                    else meet(service, id)
                }
            }
        }
        button("Taklif yoki server kodini kiritish") { codeInput("PQCD1 yoki PQCN1", 270, ::join) }
        if (server != null) button("Server kodini o‘zgartirish") { configure {} }
        label("A telefonida taklif yarating. B telefonida QR ni bir marta skanerlang yoki yuborilgan taklifni kiriting.")
        label("ID bilan ulanish uchun ikkala telefonda bir xil server kodini tanlang.")
    }

    private fun notice(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()

    private fun configured(next: (String) -> Unit) {
        val current = server
        if (current == null) configure(next) else next(current)
    }

    private fun configure(next: (String) -> Unit) {
        codeInput("PQCN1 server kodi", 200) { code ->
            if (runCatching { InternetRelay.host(code) }.isFailure) notice("Server kodi xato")
            else approve(code, next)
        }
    }

    private fun approve(code: String, next: (String) -> Unit) {
        if (server == code) {
            next(code)
            return
        }
        val host = InternetRelay.host(code)
        val message = when {
            server != null -> "Avvalgi server yoki kirish kodi o‘zgaradi. Eski suhbatlar ko‘chmaydi."
            host == "zufswxmeinjbexahmhri.supabase.co" -> "PQC Messenger loyihasining Supabase manzili."
            else -> "Boshqa server. Manzilni taklif egasi bilan tekshiring."
        }
        AlertDialog.Builder(this).setTitle("Serverni tekshiring")
            .setMessage(host + "\n\n" + message)
            .setNegativeButton("Bekor qilish", null)
            .setPositiveButton("Davom etish") { _, _ ->
                work({
                    if (MailDisk.permanent(code)) MailDisk.remember(applicationContext, code)
                }) {
                    server = code
                    home()
                    next(code)
                }
            }.show()
    }

    private fun join(text: String) {
        if (text.startsWith("PQCN1|")) {
            if (runCatching { InternetRelay.host(text) }.isFailure || !MailDisk.permanent(text)) {
                notice("Doimiy server kodi kerak")
                return
            }
            approve(text) { notice("Server tanlandi. Endi taklif yarating yoki ID kiriting.") }
            return
        }
        val parsed = runCatching { DeviceId.parse(text) }.getOrNull()
        if (parsed == null || parsed.second == local) notice("Boshqa qurilmaning taklifi kerak")
        else approve(parsed.first) { meet(it, parsed.second) }
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        if (code == 1 && results.firstOrNull() == PackageManager.PERMISSION_GRANTED) scan()
        else notice("Kameraga ruxsat kerak")
    }

    private fun requestScan() {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) scan()
        else requestPermissions(arrayOf(Manifest.permission.CAMERA), 1)
    }

    private fun scan() {
        page("Server yoki taklif QR kodini skanerlang")
        val preview = TextureView(this)
        panel.addView(preview, -1, (resources.displayMetrics.heightPixels * 0.6).toInt())
        button("Ortga") { home() }
        scanner = Scanner(this, preview) { text ->
            home()
            if (text == null) notice("Kamera ochilmadi") else join(text)
        }
    }

    private fun meet(service: String, target: String?) {
        page("Serverga ulanmoqda…")
        button("Bekor qilish") { home() }
        attempt = scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    DeviceId.meet(service, key, target) {
                        val invite = DeviceId.invite(service, local)
                        val image = bitmap(invite)
                        withContext(Dispatchers.Main) {
                            page("Mening ID • " + DeviceId.short(local))
                            val duration = if (InternetRelay.host(service).endsWith(".supabase.co"))
                                "90 soniya" else "3 daqiqa"
                            label("Ikkinchi telefon uchun bitta QR • $duration")
                            panel.addView(ImageView(this@PairingActivity).apply {
                                adjustViewBounds = true
                                setImageBitmap(image)
                            }, -1, -2)
                            button("Taklifni yuborish") {
                                val intent = Intent(Intent.ACTION_SEND).apply {
                                    type = "text/plain"
                                    putExtra(Intent.EXTRA_TEXT, invite)
                                }
                                startActivity(Intent.createChooser(intent, "Faqat suhbatdoshga yuboring"))
                            }
                            button("Bekor qilish") { home() }
                        }
                    }
                }
                val existing = withContext(Dispatchers.IO) {
                    vault.contacts().firstOrNull { it.pin.peer == result.peer.fingerprint }
                }
                if (existing != null && existing.state != IdentityVault.LocalState.ACTIVE) {
                    page("Kontakt bilan aloqa yopilgan")
                    label(if (existing.state == IdentityVault.LocalState.BLOCKED)
                        "Ulanish uchun avval Kontaktlar bo‘limida blokdan chiqaring."
                        else "Kontaktlar bo‘limida o‘chirishni yakunlang.")
                    button("Kontaktlar") {
                        startActivity(Intent(this@PairingActivity,LanChatActivity::class.java))
                        finish()
                    }
                } else confirm(result, service)
            } catch (_: TimeoutCancellationException) {
                retry(service, target)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                retry(service, target)
            }
        }
    }

    private fun retry(service: String, target: String?) {
        page("Bog‘lanib bo‘lmadi")
        label("Server ishlayotganini, ID to‘g‘riligini va birinchi telefon taklif oynasida ekanini tekshiring.")
        button("Qayta urinish") { meet(service, target) }
        button("Ortga") { home() }
    }

    private fun confirm(result: DeviceId.Match, service: String) {
        val peer = result.peer
        page("Kontakt • " + DeviceId.short(peer.fingerprint))
        label("Ikkala ekrandagi quyidagi kodlarni yuzma-yuz yoki tanish raqamga qo‘ng‘iroq qilib solishtiring.")
        label(DeviceId.checkCode(local, peer.fingerprint).chunked(20).joinToString("\n")).apply {
            typeface = Typeface.MONOSPACE
            textSize = 20f
            setTextColor(Color.rgb(94, 234, 212))
        }
        label("Barcha 8 guruh mos bo‘lsa ikkala telefonda tasdiqlang.")
        button("Bekor qilish") { home() }
        button("Kodlar mos • Suhbatni ochish") {
            page("Kontakt saqlanmoqda…")
            work({ peer.confirm(vault, peer.fingerprint) }) { pin ->
                startActivity(Intent(this, LanChatActivity::class.java).apply {
                    putExtra("peer", pin.contact.toString())
                    putExtra("revision", pin.revision)
                    putExtra("identity", pin.peer)
                    putExtra("ticket", result.ticket)
                    if (MailDisk.permanent(service)) putExtra("mailService", service)
                })
                finish()
            }
        }
    }

    override fun onPause() {
        if (scanner != null) {
            scanner?.close()
            scanner = null
            interrupted = true
        }
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        if (interrupted) {
            interrupted = false
            home()
        }
    }

    override fun onDestroy() {
        scanner?.close()
        scope.cancel()
        super.onDestroy()
    }
}
