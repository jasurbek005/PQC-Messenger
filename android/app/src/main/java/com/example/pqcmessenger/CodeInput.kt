package com.example.pqcmessenger

import android.app.Activity
import android.app.AlertDialog
import android.text.InputFilter
import android.text.InputType
import android.view.WindowManager
import android.widget.EditText

internal fun Activity.codeInput(title: String, limit: Int, accept: (String) -> Unit) {
    val field = EditText(this).apply {
        isSaveEnabled = false
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        filters = arrayOf(InputFilter.LengthFilter(limit + 1))
        hint = "Kodni shu yerga joylang"
    }
    val dialog = AlertDialog.Builder(this).setTitle(title).setView(field)
        .setNegativeButton("Bekor qilish", null)
        .setPositiveButton("Davom etish") { _, _ ->
            val value = field.text.toString().trim()
            field.text.clear()
            accept(value)
        }.create()
    dialog.window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
    dialog.show()
}
