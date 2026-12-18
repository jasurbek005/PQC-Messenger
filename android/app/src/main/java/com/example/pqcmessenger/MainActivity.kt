package com.example.pqcmessenger

import android.app.AlertDialog
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.view.Gravity
import android.view.WindowManager
import android.widget.RadioGroup
import androidx.core.widget.doAfterTextChanged
import com.example.pqcmessenger.crypto.AddressBook
import com.example.pqcmessenger.crypto.IdentityVault.LocalState
import com.example.pqcmessenger.ui.HomeFilter
import com.example.pqcmessenger.ui.HomeKind
import com.example.pqcmessenger.ui.HomeRow
import com.example.pqcmessenger.ui.HomeTarget
import com.example.pqcmessenger.ui.filterHomeRows
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import android.content.Intent
import com.example.pqcmessenger.ui.PqcDesign
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.example.pqcmessenger.data.ConversationEntity
import com.example.pqcmessenger.data.ConversationRepository
import kotlinx.coroutines.launch

class MainActivity : AppCompatActivity() {

    private lateinit var repository: ConversationRepository

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        setContentView(R.layout.activity_main)

        window.statusBarColor = getColor(R.color.pqc_background)
        window.navigationBarColor = getColor(R.color.pqc_background)

        secondaryButton(findViewById<Button>(R.id.lanChat))
        PqcDesign.primaryButton(findViewById<Button>(R.id.pairDevice))
        secondaryButton(findViewById<Button>(R.id.newChatButton))
        findViewById<Button>(R.id.lanChat).setOnClickListener {
            startActivity(Intent(this, LanChatActivity::class.java))
        }
        findViewById<Button>(R.id.pairDevice).setOnClickListener {
            startActivity(Intent(this, PairingActivity::class.java))
        }

        repository = ConversationRepository(applicationContext)

        ViewCompat.setOnApplyWindowInsetsListener(
            findViewById(R.id.main)
        ) { view, insets ->
            val bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars()
            )
            val pad = PqcDesign.dp(this, 16)
            view.setPadding(
                bars.left + pad,
                bars.top + pad,
                bars.right + pad,
                bars.bottom + pad
            )
            insets
        }

        val container = findViewById<LinearLayout>(
            R.id.conversationsContainer
        )
        val emptyText = findViewById<TextView>(
            R.id.emptyConversationsText
        )
        val newChatButton = findViewById<Button>(
            R.id.newChatButton
        )

        val search = findViewById<EditText>(R.id.homeSearch)
        val filters = findViewById<RadioGroup>(R.id.homeFilters)
        val notice = findViewById<TextView>(R.id.homeNotice)
        var locals = emptyList<ConversationEntity>()
        var contacts = emptyList<HomeRow>()
        var localLoaded = false
        var contactsLoaded = false
        var localError = false
        var contactsError = false

        fun renderHome() {
            val filter = when (filters.checkedRadioButtonId) {
                R.id.homeContactFilter -> HomeFilter.CONTACTS
                R.id.homeLocalFilter -> HomeFilter.LOCAL
                else -> HomeFilter.ALL
            }
            val localRows = locals.map { conversation ->
                HomeRow(conversation.title, "Mahalliy suhbat", "", HomeKind.LOCAL,
                    HomeTarget.Local(conversation.id))
            }
            val visible = filterHomeRows(contacts + localRows, filter, search.text.toString())
            container.removeAllViews()
            visible.forEach { row ->
                addHomeRow(container, row, open = {
                    when (val target = row.target) {
                        is HomeTarget.Local -> openConversation(target.id)
                        is HomeTarget.Peer -> openHomePeer(target)
                    }
                }, options = {
                    when (val target = row.target) {
                        is HomeTarget.Local -> {
                            locals.firstOrNull { it.id == target.id }?.let { showConversationMenu(it) }
                        }
                        is HomeTarget.Peer -> openContactManagement()
                    }
                })
            }
            val problem = listOfNotNull(
                if (contactsError) "Kontaktlar ochilmadi. Kontaktlar yoki QR / ID bo‘limini tekshiring." else null,
                if (localError) "Mahalliy suhbatlarni o‘qib bo‘lmadi." else null
            ).joinToString("\n")
            notice.text = problem
            notice.visibility = if (problem.isEmpty()) View.GONE else View.VISIBLE
            emptyText.text = when {
                !contactsLoaded || !localLoaded -> "Yuklanmoqda…"
                localError || contactsError -> "Ro‘yxat qisman mavjud"
                search.text.isNotBlank() -> "Mos suhbat topilmadi"
                else -> "Hozircha suhbat yo‘q"
            }
            emptyText.visibility = if (visible.isEmpty()) View.VISIBLE else View.GONE
        }

        search.doAfterTextChanged { renderHome() }
        filters.setOnCheckedChangeListener { _, _ -> renderHome() }

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) {
                locals = emptyList()
                contacts = emptyList()
                localLoaded = false
                contactsLoaded = false
                localError = false
                contactsError = false
                renderHome()
                try {
                    launch {
                        try {
                            repository.getAllConversations().collect {
                                locals = it
                                localLoaded = true
                                renderHome()
                            }
                        } catch (e: CancellationException) {
                            throw e
                        } catch (_: Exception) {
                            locals = emptyList()
                            localLoaded = true
                            localError = true
                            renderHome()
                        }
                    }
                    launch {
                        try {
                            contacts = withContext(Dispatchers.IO) { loadHomeContacts() }
                        } catch (e: CancellationException) {
                            throw e
                        } catch (_: Exception) {
                            contacts = emptyList()
                            contactsError = true
                        }
                        contactsLoaded = true
                        renderHome()
                    }
                    kotlinx.coroutines.awaitCancellation()
                } finally {
                    locals = emptyList()
                    contacts = emptyList()
                    container.removeAllViews()
                    emptyText.text = ""
                    notice.text = ""
                }
            }
        }

        newChatButton.setOnClickListener {
            newChatButton.isEnabled = false

            lifecycleScope.launch {
                try {
                    val id = repository.createConversation(
                        "Yangi suhbat"
                    )
                    openConversation(id)
                } catch (e: Exception) {
                    Toast.makeText(
                        this@MainActivity,
                        "Suhbat yaratilmadi",
                        Toast.LENGTH_SHORT
                    ).show()
                } finally {
                    newChatButton.isEnabled = true
                }
            }
        }
    }

    private fun secondaryButton(button: Button) {
        button.isAllCaps = false
        button.textSize = 14f
        button.minHeight = PqcDesign.dp(this, 48)
        button.backgroundTintList = null
        button.setBackgroundResource(R.drawable.pqc_surface)
        button.setTextColor(android.content.res.ColorStateList(
            arrayOf(intArrayOf(-android.R.attr.state_enabled), intArrayOf()),
            intArrayOf(getColor(R.color.pqc_text_secondary), getColor(R.color.pqc_text))
        ))
    }

    private fun loadHomeContacts(): List<HomeRow> =
        AddressBook(applicationContext).list().mapNotNull { item ->
            val state = item.contact.state
            if (state == LocalState.REVOKED) return@mapNotNull null
            val subtitle = when (state) {
                LocalState.ACTIVE -> "Kontakt • suhbat va tarix"
                LocalState.BLOCKED -> "Bloklangan"
                LocalState.DELETING -> "O‘chirishni yakunlash kerak"
                LocalState.REVOKED -> error("Revoked contact")
            }
            HomeRow(item.title, "$subtitle · ${item.short}", item.short, HomeKind.CONTACT,
                HomeTarget.Peer(item.pin.contact.toString(), item.pin.local, item.pin.peer,
                    item.pin.revision, state == LocalState.ACTIVE))
        }

    private fun openContactManagement() {
        startActivity(Intent(this, LanChatActivity::class.java))
    }

    private fun openHomePeer(target: HomeTarget.Peer) {
        if (!target.active) {
            openContactManagement()
            return
        }
        startActivity(Intent(this, LanChatActivity::class.java).apply {
            putExtra("homePeer", target.id)
            putExtra("homeLocal", target.local)
            putExtra("homeIdentity", target.identity)
            putExtra("homeRevision", target.revision)
        })
    }

    private fun addHomeRow(
        container: LinearLayout, row: HomeRow,
        open: () -> Unit, options: () -> Unit
    ) {
        fun dp(n: Int) = PqcDesign.dp(this, n)
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = dp(72)
            setPadding(dp(12), dp(12), dp(12), dp(12))
            setBackgroundResource(R.drawable.pqc_surface)
            isSaveEnabled = false
            isFocusable = true
            setOnClickListener { open() }
            setOnLongClickListener { options(); true }
        }
        val avatar = TextView(this).apply {
            val name = row.title.trim()
            text = if (name.isEmpty()) "?" else
                String(Character.toChars(name.codePointAt(0))).uppercase()
            textSize = 20f
            setTypeface(null, Typeface.BOLD)
            setTextColor(getColor(R.color.pqc_text))
            gravity = Gravity.CENTER
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            isSaveEnabled = false
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(if (row.kind == HomeKind.CONTACT)
                    Color.rgb(25, 70, 78) else Color.rgb(47, 55, 74))
            }
        }
        card.addView(avatar, LinearLayout.LayoutParams(dp(44), dp(44)))
        val details = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), 0, dp(8), 0)
            isSaveEnabled = false
        }
        details.addView(TextView(this).apply {
            text = row.title
            textSize = 17f
            setTypeface(null, Typeface.BOLD)
            setTextColor(getColor(R.color.pqc_text))
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
            isSaveEnabled = false
        })
        details.addView(TextView(this).apply {
            text = row.subtitle
            textSize = 13f
            setTextColor(if ((row.target as? HomeTarget.Peer)?.active == false)
                Color.rgb(251, 191, 36) else getColor(R.color.pqc_text_secondary))
            isSaveEnabled = false
        })
        card.addView(details, LinearLayout.LayoutParams(0, -2, 1f))
        val more = Button(this).apply {
            text = "⋯"
            textSize = 20f
            contentDescription = "Suhbat amallari"
            setAllCaps(false)
            backgroundTintList = null
            setBackgroundResource(R.drawable.pqc_surface)
            setTextColor(getColor(R.color.pqc_text))
            minWidth = dp(48)
            minHeight = dp(48)
            setPadding(0, 0, 0, 0)
            setOnClickListener { options() }
        }
        card.addView(more, LinearLayout.LayoutParams(dp(48), -2))
        container.addView(card, LinearLayout.LayoutParams(-1, -2).apply {
            bottomMargin = dp(8)
        })
    }

    private fun showConversationMenu(conversation: ConversationEntity) {
        val options = arrayOf(
            "Nomini o'zgartirish",
            "Suhbatni o'chirish"
        )

        AlertDialog.Builder(this)
            .setTitle(conversation.title)
            .setItems(options) { _, which ->
                when (which) {
                    0 -> showRenameDialog(conversation)
                    1 -> showDeleteDialog(conversation)
                }
            }
            .show()
    }

    private fun showDeleteDialog(conversation: ConversationEntity) {
        AlertDialog.Builder(this)
            .setTitle("Suhbatni o'chirish")
            .setMessage(
                "'${conversation.title}' suhbati va uning barcha " +
                "xabarlari o'chiriladi. Davom etasizmi?"
            )
            .setNegativeButton("Bekor qilish", null)
            .setPositiveButton("O'chirish") { _, _ ->
                lifecycleScope.launch {
                    try {
                        repository.deleteConversation(conversation.id)
                        Toast.makeText(
                            this@MainActivity,
                            "Suhbat o'chirildi",
                            Toast.LENGTH_SHORT
                        ).show()
                    } catch (e: Exception) {
                        Toast.makeText(
                            this@MainActivity,
                            "Suhbatni o'chirib bo'lmadi",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                }
            }
            .show()
    }

    private fun showRenameDialog(conversation: ConversationEntity) {
        val input = EditText(this).apply {
            setText(conversation.title)
            selectAll()
            setSingleLine(true)
        }

        val dialog = AlertDialog.Builder(this)
            .setTitle("Suhbat nomini o'zgartirish")
            .setView(input)
            .setNegativeButton("Bekor qilish", null)
            .setPositiveButton("Saqlash", null)
            .create()

        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                .setOnClickListener {
                    val title = input.text.toString().trim()

                    if (title.isEmpty()) {
                        input.error = "Suhbat nomini kiriting"
                        return@setOnClickListener
                    }

                    lifecycleScope.launch {
                        try {
                            repository.renameConversation(
                                conversation.id,
                                title
                            )
                            dialog.dismiss()
                        } catch (e: Exception) {
                            Toast.makeText(
                                this@MainActivity,
                                "Suhbat nomi saqlanmadi",
                                Toast.LENGTH_SHORT
                            ).show()
                        }
                    }
                }
        }

        dialog.show()
    }

    private fun openConversation(id: String) {
        val intent = Intent(this, ChatActivity::class.java).apply {
            putExtra("conversationId", id)
        }
        startActivity(intent)
    }
}
