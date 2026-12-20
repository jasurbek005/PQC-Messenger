package com.example.pqcmessenger.ui

import android.app.Activity
import android.app.Dialog
import android.view.WindowManager
import android.widget.*
import com.example.pqcmessenger.R
import com.example.pqcmessenger.crypto.MailStore
import kotlinx.coroutines.*
import java.text.DateFormat
import java.util.Date

/** Only an explicit refresh contacts the media service. */
internal class MediaPermissionPanel(
    private val host: Activity, private val scope: CoroutineScope, settings: LinearLayout
) {
    private var store: MailStore? = null
    private var job: Job? = null
    private var dialog: Dialog? = null
    private var generation = 0
    private fun dp(n: Int) = PqcDesign.dp(host,n)

    private fun button(label: String) = Button(host).apply {
        ChatDesign.secondaryButton(this)
        text = label
        isSaveEnabled = false
        minHeight = dp(48)
    }
    private val open = button("Media ruxsatlari").apply {
        isEnabled = false
        setOnClickListener { store?.let { load(it) } }
    }
    init { settings.addView(open,LinearLayout.LayoutParams(-1,-2)) }

    fun bind(value: MailStore) {
        unbind()
        store = value
        open.isEnabled = true
    }

    fun unbind() {
        generation++
        store = null
        open.isEnabled = false
        job?.cancel()
        job = null
        dialog?.dismiss()
        dialog = null
    }

    private fun current(value: MailStore, token: Int) =
        store === value && token == generation && !host.isFinishing && !host.isDestroyed

    private fun load(value: MailStore, change: Boolean? = null, refresh: Boolean = false) {
        if (!open.isEnabled || job?.isActive == true) return
        val token = generation
        open.isEnabled = false
        job = scope.launch {
            try {
                val state = withContext(Dispatchers.IO) {
                    if (change != null) value.mediaOptIn(change)
                    if (refresh) value.refreshMediaPermissions() else value.mediaPermissions()
                }
                if (!current(value,token)) return@launch
                if (change == null) show(value,token,state)
                else {
                    val message = if (state.enabled) "Mahalliy ruxsat saqlandi" else "Media ruxsati bekor qilindi"
                    Toast.makeText(host,message,Toast.LENGTH_SHORT).show()
                }
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) {
                if (current(value,token)) Toast.makeText(host,
                    if (refresh) "Media serveri yoki aloqa mavjud emas. Ruxsatlarni tekshiring." else "Ruxsat holatini tekshirib bo‘lmadi.",Toast.LENGTH_LONG).show()
            } finally {
                if (current(value,token)) open.isEnabled = true
            }
        }
    }

    private fun show(value: MailStore, token: Int,
                     state: com.example.pqcmessenger.media.MediaGrants.Permissions) {
        val box = Dialog(host)
        box.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE)
        box.window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val content = LinearLayout(host).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(host.getColor(R.color.pqc_background))
            setPadding(dp(20),dp(18),dp(20),dp(12))
        }
        fun line(label: String, size: Float, secondary: Boolean = false) {
            content.addView(TextView(host).apply {
                isSaveEnabled = false
                text = label
                textSize = size
                setTextColor(host.getColor(if (secondary) R.color.pqc_text_secondary else R.color.pqc_text))
                setPadding(0,0,0,dp(12))
            })
        }
        val format = DateFormat.getDateTimeInstance(DateFormat.SHORT,DateFormat.SHORT)
        line("Media ruxsatlari",21f)
        line(MediaPermissionText.describe(state,System.currentTimeMillis()/1000) {
            format.format(Date(it * 1000))
        },16f)
        line(MediaPermissionText.notice(state.enabled),14f,true)
        if (state.enabled) {
            line("Ikkala telefonda ruxsatni yangilang. Javob kutilsa, birinchi telefonda yana yangilang.",14f,true)
            content.addView(button("Ruxsatlarni yangilash").apply {
                setOnClickListener {
                    if (current(value,token) && dialog === box) {
                        box.dismiss()
                        load(value,refresh = true)
                    }
                }
            })
        }
        val action = button(if (state.enabled) "Ruxsatni bekor qilish" else "Ruxsat berish")
        action.setOnClickListener {
            if (current(value,token) && dialog === box) {
                box.dismiss()
                load(value,!state.enabled)
            }
        }
        content.addView(action)
        content.addView(button("Yopish").apply { setOnClickListener { box.dismiss() } })
        box.setContentView(ScrollView(host).apply { addView(content) })
        box.setOnDismissListener { if (dialog === box) dialog = null }
        dialog = box
        box.show()
        box.window?.setLayout(minOf(dp(400),host.resources.displayMetrics.widthPixels - dp(24)),-2)
    }
}
