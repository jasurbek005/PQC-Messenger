package com.example.pqcmessenger.ui

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.util.TypedValue
import android.widget.Button
import android.widget.TextView
import com.example.pqcmessenger.R
import kotlin.math.roundToInt

internal object PqcDesign {

    fun dp(context: Context, value: Int): Int =
        TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value.toFloat(),
            context.resources.displayMetrics
        ).roundToInt()

    fun color(context: Context, resource: Int): Int =
        context.getColor(resource)

    fun heading(view: TextView) {
        view.textSize = 24f
        view.setTypeface(null, Typeface.BOLD)
        view.setTextColor(color(view.context, R.color.pqc_text))
    }

    fun secondary(view: TextView) {
        view.textSize = 14f
        view.setTextColor(
            color(view.context, R.color.pqc_text_secondary)
        )
    }

    fun primaryButton(button: Button) {
        val context = button.context

        button.isAllCaps = false
        button.textSize = 16f
        button.minHeight = dp(context, 48)
        button.backgroundTintList = null
        button.setBackgroundResource(
            R.drawable.pqc_button_primary
        )
        button.setTextColor(
            ColorStateList(
                arrayOf(
                    intArrayOf(-android.R.attr.state_enabled),
                    intArrayOf()
                ),
                intArrayOf(
                    color(context, R.color.pqc_text_secondary),
                    color(context, R.color.pqc_background)
                )
            )
        )
        button.setPadding(
            dp(context, 16),
            dp(context, 12),
            dp(context, 16),
            dp(context, 12)
        )
    }

    fun bubble(view: TextView, outgoing: Boolean) {
        val context = view.context

        view.setBackgroundResource(
            if (outgoing) R.drawable.pqc_bubble_outgoing
            else R.drawable.pqc_bubble_incoming
        )

        view.setTextColor(color(context, R.color.pqc_text))
        view.textSize = 16f
        view.isSaveEnabled = false

        view.setPadding(
            dp(context, 14),
            dp(context, 10),
            dp(context, 14),
            dp(context, 10)
        )
    }
}
