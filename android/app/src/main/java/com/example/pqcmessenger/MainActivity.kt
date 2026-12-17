package com.example.pqcmessenger

import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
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
        setContentView(R.layout.activity_main)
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
            view.setPadding(
                bars.left,
                bars.top,
                bars.right,
                bars.bottom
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

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                repository.getAllConversations().collect { conversations ->
                    container.removeAllViews()

                    emptyText.visibility = if (conversations.isEmpty()) {
                        View.VISIBLE
                    } else {
                        View.GONE
                    }

                    conversations.forEach { conversation ->
                        addConversationItem(container, conversation)
                    }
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

    private fun addConversationItem(
        container: LinearLayout,
        conversation: ConversationEntity
    ) {
        val item = TextView(this).apply {
            text = conversation.title
            textSize = 17f
            setTextColor(Color.WHITE)
            setPadding(32, 28, 32, 28)

            background = GradientDrawable().apply {
                setColor(Color.rgb(31, 41, 55))
                cornerRadius = 20f
            }

            setOnClickListener {
                openConversation(conversation.id)
            }

            setOnLongClickListener {
                showConversationMenu(conversation)
                true
            }
        }

        val params = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply {
            setMargins(0, 8, 0, 8)
        }

        container.addView(item, params)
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
