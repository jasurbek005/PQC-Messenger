package com.example.pqcmessenger

import android.app.Activity
import android.app.AlertDialog
import android.graphics.Color
import android.text.InputFilter
import android.text.InputType
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.core.widget.doAfterTextChanged
import com.example.pqcmessenger.crypto.AddressBook.Item
import com.example.pqcmessenger.crypto.IdentityVault.LocalState

internal class ContactPanel(
    private val host: Activity,
    private val items: List<Item>,
    private val open: (Item) -> Unit,
    private val change: (Item, Action, String) -> Unit
) {
    enum class Action { NAME, BLOCK, UNBLOCK, REMOVE }
    private val pad = (12 * host.resources.displayMetrics.density).toInt()
    private var rows = items
    private val adapter = object : BaseAdapter() {
        override fun getCount() = rows.size
        override fun getItem(position: Int) = rows[position]
        override fun getItemId(position: Int) = position.toLong()
        override fun getView(position: Int, recycled: View?, parent: ViewGroup): View {
            val item = getItem(position)
            val state = item.contact.state
            return (recycled as? TextView ?: TextView(host)).apply {
                setPadding(pad,pad,pad,pad)
                textSize = 17f
                setTextColor(if (state == LocalState.ACTIVE) Color.WHITE else Color.rgb(255,190,144))
                text = item.title + when (state) {
                    LocalState.BLOCKED -> "\nBloklangan"
                    LocalState.DELETING -> "\nO‘chirishni yakunlash kerak"
                    else -> ""
                }
            }
        }
    }

    fun attach(root: LinearLayout) {
        val field = EditText(host).apply {
            isSaveEnabled = false
            hint = "Ism yoki ID bo‘yicha qidirish"
            setTextColor(Color.WHITE)
            setHintTextColor(Color.LTGRAY)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            setSingleLine()
        }
        root.addView(field,-1,-2)
        val empty = TextView(host).apply {
            text = "Mos kontakt topilmadi"
            setTextColor(Color.LTGRAY)
        }
        root.addView(empty)
        val list = ListView(host).apply {
            setAdapter(this@ContactPanel.adapter)
            setEmptyView(empty)
            setOnItemClickListener { _,_,position,_ -> options(rows[position]) }
        }
        root.addView(list,LinearLayout.LayoutParams(-1,0,1f))
        field.doAfterTextChanged { input ->
            rows = items.filter { it.matches(input.toString()) }
            adapter.notifyDataSetChanged()
        }
    }

    private fun options(item: Item) {
        val menu = mutableListOf<Pair<String, () -> Unit>>()
        when (item.contact.state) {
            LocalState.ACTIVE -> {
                menu.add("Suhbat va tarix" to { open(item) })
                menu.add("Ism berish yoki o‘zgartirish" to { rename(item) })
                menu.add("Bloklash" to { confirm(item,Action.BLOCK) })
            }
            LocalState.BLOCKED -> menu.add("Blokdan chiqarish" to { confirm(item,Action.UNBLOCK) })
            LocalState.DELETING -> Unit
            LocalState.REVOKED -> return
        }
        menu.add("Kalit izini ko‘rish" to {
            AlertDialog.Builder(host).setTitle(item.short)
                .setMessage(item.pin.peer.uppercase().chunked(4).joinToString(" "))
                .setPositiveButton("Yopish",null).show()
            Unit
        })
        menu.add("Kontaktni o‘chirish" to { confirm(item,Action.REMOVE) })
        AlertDialog.Builder(host).setTitle(item.title)
            .setItems(menu.map { it.first }.toTypedArray()) { _,i -> menu[i].second() }
            .setNegativeButton("Ortga",null).show()
    }

    private fun rename(item: Item) {
        val name = EditText(host).apply {
            isSaveEnabled = false
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            filters = arrayOf(InputFilter.LengthFilter(48))
            setText(item.name)
            setSelection(item.name.length)
            hint = "Kontakt ismi"
        }
        AlertDialog.Builder(host).setTitle(item.short).setView(name)
            .setMessage("Ism faqat shu telefonda saqlanadi. Ismni olib tashlash uchun maydonni bo‘sh qoldiring.")
            .setNegativeButton("Bekor qilish",null)
            .setPositiveButton("Saqlash") { _,_ -> change(item, Action.NAME, name.text.toString()) }
            .show()
    }

    private fun confirm(item: Item, action: Action) {
        val (title,detail) = when (action) {
            Action.BLOCK -> "Bloklash" to "Bu telefonda aloqa va fon rejimi to‘xtaydi. Tarix saqlanadi. Server yangi xabarlarni vaqtincha saqlashi mumkin."
            Action.UNBLOCK -> "Blokdan chiqarish" to "Chat ochilganda avvalgi navbatdagi xabarlar yuborilishi va olinishi mumkin. Fon rejimini alohida yoqing."
            Action.REMOVE -> "O‘chirish" to "Ism, ishonch yozuvi, ikkala chat tarixi, pochta kalitlari va navbat shu telefondan o‘chadi. Buni qaytarib bo‘lmaydi. Server va ikkinchi telefon nusxalari qoladi. Qayta ulanish uchun ikkinchi telefonda ham kontaktni o‘chirib, yangidan juftlang."
            else -> return
        }
        AlertDialog.Builder(host).setTitle(title + " • " + item.short)
            .setMessage(detail).setNegativeButton("Bekor qilish",null)
            .setPositiveButton(title) { _,_ -> change(item,action,"") }.show()
    }
}
