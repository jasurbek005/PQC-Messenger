package com.example.pqcmessenger.ui

import android.content.Context
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import com.example.pqcmessenger.R

/** Shared Android chat views; no message persistence, transport or trust decisions. */
internal object ChatDesign {
    private fun dp(context: Context, n: Int) = PqcDesign.dp(context, n)

    class Header(
        private val avatar: TextView,
        private val name: TextView,
        private val detail: TextView
    ) {
        fun identity(title: String, subtitle: String) {
            name.text = title
            detail.text = subtitle
            val initial = title.trim()
            avatar.text = if (initial.isEmpty()) "?" else
                String(Character.toChars(initial.codePointAt(0))).uppercase()
        }
    }

    fun header(parent: LinearLayout, title: String, subtitle: String, back: () -> Unit): Header {
        val ctx = parent.context
        val row = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(ctx, 4), 0, dp(ctx, 10))
            isSaveEnabled = false
        }
        val backButton = Button(ctx).apply {
            text = "‹"
            contentDescription = "Ortga"
            secondaryButton(this)
            textSize = 28f
            setPadding(0, 0, 0, 0)
            minWidth = dp(ctx, 48)
            setOnClickListener { back() }
        }
        row.addView(backButton, LinearLayout.LayoutParams(dp(ctx, 48), dp(ctx, 48)))
        val avatar = TextView(ctx).apply {
            gravity = Gravity.CENTER
            textSize = 18f
            setTypeface(null, Typeface.BOLD)
            setTextColor(ctx.getColor(R.color.pqc_text))
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(android.graphics.Color.rgb(25, 70, 78))
            }
            isSaveEnabled = false
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        row.addView(avatar, LinearLayout.LayoutParams(dp(ctx, 42), dp(ctx, 42)).apply {
            marginStart = dp(ctx, 10)
        })
        val titles = LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(ctx, 12), 0, 0, 0)
            isSaveEnabled = false
        }
        val name = TextView(ctx).apply {
            setTextColor(ctx.getColor(R.color.pqc_text))
            textSize = 21f
            setTypeface(null, Typeface.BOLD)
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
            isSaveEnabled = false
        }
        val detail = TextView(ctx).apply {
            PqcDesign.secondary(this)
            isSaveEnabled = false
        }
        titles.addView(name)
        titles.addView(detail)
        row.addView(titles, LinearLayout.LayoutParams(0, -2, 1f))
        parent.addView(row, LinearLayout.LayoutParams(-1, -2))
        return Header(avatar, name, detail).also { it.identity(title, subtitle) }
    }

    fun secondaryButton(button: Button) {
        val ctx = button.context
        button.isAllCaps = false
        button.textSize = 14f
        button.minHeight = dp(ctx, 48)
        button.backgroundTintList = null
        button.setBackgroundResource(R.drawable.pqc_surface)
        button.setTextColor(ctx.getColor(R.color.pqc_text))
    }

    fun composer(input: EditText, send: Button) {
        val ctx = input.context
        input.backgroundTintList = null
        input.setBackgroundResource(R.drawable.pqc_surface)
        input.setTextColor(ctx.getColor(R.color.pqc_text))
        input.setHintTextColor(ctx.getColor(R.color.pqc_text_secondary))
        input.textSize = 16f
        input.minHeight = dp(ctx, 48)
        input.maxLines = 4
        input.setPadding(dp(ctx, 14), dp(ctx, 10), dp(ctx, 14), dp(ctx, 10))
        input.isSaveEnabled = false
        input.imeOptions = input.imeOptions or EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
        if (Build.VERSION.SDK_INT >= 26) input.importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
        PqcDesign.primaryButton(send)
        send.isSaveEnabled = false
        (send.layoutParams as? LinearLayout.LayoutParams)?.let {
            it.marginStart = dp(ctx, 8)
            send.layoutParams = it
        }
    }

    /** Return the body view, so MailActivity can check the visible last line. */
    fun bubble(
        feed: LinearLayout, text: String, outgoing: Boolean,
        metadata: String? = null, seen: Boolean = false
    ): TextView {
        val ctx = feed.context
        val limit = (ctx.resources.displayMetrics.widthPixels * .72f).toInt()
        val card = LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundResource(if (outgoing) R.drawable.pqc_bubble_outgoing else R.drawable.pqc_bubble_incoming)
            setPadding(dp(ctx, 13), dp(ctx, 9), dp(ctx, 13), dp(ctx, 9))
            isSaveEnabled = false
        }
        val body = TextView(ctx).apply {
            this.text = text
            textSize = 16f
            setTextColor(ctx.getColor(R.color.pqc_text))
            maxWidth = limit
            isSaveEnabled = false
        }
        card.addView(body, LinearLayout.LayoutParams(-2, -2))
        if (!metadata.isNullOrEmpty()) {
            val caption = TextView(ctx).apply {
                this.text = metadata
                textSize = 12f
                setTextColor(if (seen) android.graphics.Color.rgb(101, 190, 255)
                    else ctx.getColor(R.color.pqc_text_secondary))
                maxWidth = limit
                isSaveEnabled = false
            }
            card.addView(caption, LinearLayout.LayoutParams(-2, -2).apply {
                gravity = Gravity.END
                topMargin = dp(ctx, 5)
            })
        }
        feed.addView(card, LinearLayout.LayoutParams(-2, -2).apply {
            gravity = if (outgoing) Gravity.END else Gravity.START
            bottomMargin = dp(ctx, 8)
            if (outgoing) marginStart = dp(ctx, 24) else marginEnd = dp(ctx, 24)
        })
        return body
    }

    fun empty(feed: LinearLayout, message: String) {
        feed.addView(TextView(feed.context).apply {
            text = message
            PqcDesign.secondary(this)
            gravity = Gravity.CENTER
            setPadding(0, dp(context, 36), 0, dp(context, 24))
            isSaveEnabled = false
        }, LinearLayout.LayoutParams(-1, -2))
    }
}
