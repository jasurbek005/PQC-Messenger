package com.example.pqcmessenger

import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.example.pqcmessenger.data.ChatMessage
import com.example.pqcmessenger.data.MessageRepository
import kotlinx.coroutines.launch

class ChatActivity : AppCompatActivity() {

    private lateinit var repository: MessageRepository

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_chat)

        repository = MessageRepository(applicationContext)

        val messageInput = findViewById<EditText>(R.id.messageInput)
        val sendButton = findViewById<Button>(R.id.sendButton)
        val messagesContainer = findViewById<LinearLayout>(R.id.messagesContainer)
        val messagesScrollView = findViewById<ScrollView>(R.id.messagesScrollView)

        val conversationId = intent.getStringExtra("conversationId")
            ?: "default_conversation"

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                repository.getMessages(conversationId).collect { messages ->
                    messagesContainer.removeAllViews()

                    messages.forEach { message ->
                        addMessageBubble(messagesContainer, message)
                    }

                    messagesScrollView.post {
                        messagesScrollView.fullScroll(ScrollView.FOCUS_DOWN)
                    }
                }
            }
        }

        sendButton.setOnClickListener {
            val message = messageInput.text.toString().trim()

            if (message.isEmpty()) {
                Toast.makeText(this, "Xabar yozing", Toast.LENGTH_SHORT).show()
            } else {
                sendButton.isEnabled = false

                lifecycleScope.launch {
                    try {
                        repository.saveMessage(
                            conversationId = conversationId,
                            text = message,
                            isOutgoing = true
                        )
                        messageInput.text.clear()
                    } catch (e: Exception) {
                        Toast.makeText(
                            this@ChatActivity,
                            "Xabar saqlanmadi",
                            Toast.LENGTH_SHORT
                        ).show()
                    } finally {
                        sendButton.isEnabled = true
                    }
                }
            }
        }
    }

    private fun addMessageBubble(
        container: LinearLayout,
        message: ChatMessage
    ) {
        val bubble = TextView(this).apply {
            text = message.text
            textSize = 16f
            setTextColor(Color.WHITE)
            setPadding(32, 20, 32, 20)

            background = GradientDrawable().apply {
                setColor(
                    if (message.isOutgoing) {
                        Color.rgb(37, 99, 235)
                    } else {
                        Color.rgb(55, 65, 81)
                    }
                )
                cornerRadius = 24f
            }
        }

        val params = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply {
            gravity = if (message.isOutgoing) Gravity.END else Gravity.START
            setMargins(40, 8, 8, 8)
        }

        container.addView(bubble, params)
    }
}
