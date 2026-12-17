package com.example.pqcmessenger

import android.Manifest
import android.app.Activity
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
    private lateinit var local: String
    private lateinit var images: List<Bitmap>
    private lateinit var panel: LinearLayout
    private var animation: Job? = null
    private var scanner: Scanner? = null
    private var interrupted = false

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        page("Qurilma kaliti ochilmoqda…")
        work({
            val key = vault.openOrProvision()
            IdentityVault.fingerprint(key) to PeerQr.frames(key).map { bitmap(it) }
        }) { (id, codes) ->
            local = id
            images = codes
            showCode()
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
        animation?.cancel()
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

    private fun showCode() {
        page("Mening qurilmam")
        fingerprint(local)
        val image = ImageView(this).apply {
            adjustViewBounds = true
            contentDescription = "Ochiq kalit QR kodi"
        }
        panel.addView(image, -1, -2)
        val counter = label("")
        button("Boshqa telefonni skanerlash") {
            if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
                scan()
            else requestPermissions(arrayOf(Manifest.permission.CAMERA), 1)
        }
        label("Bir telefon kodni ko‘rsatsin, ikkinchisi skanerlasin. Keyin almashing.")
        animation = scope.launch {
            var index = 0
            while (isActive) {
                image.setImageBitmap(images[index])
                counter.text = "QR  ${index + 1} / ${images.size}"
                delay(1500)
                index = (index + 1) % images.size
            }
        }
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        if (code != 1) return
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) scan()
        else Toast.makeText(this, "Skanerlash uchun kamera ruxsati kerak", Toast.LENGTH_LONG).show()
    }

    private fun scan() {
        page("Kontaktni skanerlash")
        val progress = label("Telefonni to‘rtta kadr o‘qilguncha tutib turing")
        val preview = TextureView(this)
        panel.addView(preview, -1, (resources.displayMetrics.heightPixels * 0.55).toInt())
        button("Bekor qilish") { showCode() }
        val parts = PeerQr.Collector(local)
        scanner = Scanner(this, preview) { text ->
            try {
                parts.accept(requireNotNull(text))
            } catch (_: IllegalArgumentException) {
                page(if (text == null) "Kamera ochilmadi" else "QR mos kelmadi")
                label("Bitta boshqa telefonning qurilma kodini skanerlang.")
                button("Qaytish") { showCode() }
                return@Scanner
            }
            progress.text = "O‘qildi  ${parts.progress} / ${PeerQr.COUNT}"
            if (parts.progress == PeerQr.COUNT) {
                page("Ochiq kalit tekshirilmoqda…")
                work({ parts.finish() }) { confirm(it) }
            }
        }
    }

    private fun confirm(peer: PeerQr.Candidate) {
        page("Kontaktning kalit izi")
        fingerprint(peer.fingerprint)
        label("Boshqa telefondagi “Mening qurilmam” ekraniga qarang. Barcha 16 guruh bir xil bo‘lsa tasdiqlang.")
        button("Mos kelmadi • Bekor qilish") { showCode() }
        button("Barcha guruhlar mos • Tasdiqlash") {
            page("Saqlanmoqda…")
            work({ peer.confirm(vault, peer.fingerprint) }) { pin ->
                page("Kontakt tasdiqlandi")
                fingerprint(pin.peer)
                label("Ikkinchi telefon ham sizning kodingizni skanerlashi kerak.")
                button("Mening QR kodim") { showCode() }
                button("Bosh sahifa") { finish() }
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
            showCode()
        }
    }

    override fun onDestroy() {
        scope.cancel()
        scanner?.close()
        super.onDestroy()
    }
}
