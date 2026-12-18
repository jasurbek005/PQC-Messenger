package com.example.pqcmessenger

import android.os.Bundle
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.example.pqcmessenger.data.ChatMessage
import com.example.pqcmessenger.data.ConversationRepository
import com.example.pqcmessenger.ui.ChatDesign
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.example.pqcmessenger.ui.PqcDesign
import java.text.DateFormat
import java.util.Date
import kotlinx.coroutines.CancellationException
import com.example.pqcmessenger.data.MessageRepository
import kotlinx.coroutines.launch

class ChatActivity : AppCompatActivity() {

    private lateinit var repository: MessageRepository
    private lateinit var feed: LinearLayout
    private val dateFormat = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        window.statusBarColor = getColor(R.color.pqc_background)
        window.navigationBarColor = getColor(R.color.pqc_background)
        setContentView(R.layout.activity_chat)
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.chatRoot)) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            val dp = PqcDesign.dp(this, 12)
            view.setPadding(bars.left + dp, bars.top + dp, bars.right + dp, bars.bottom + dp)
            insets
        }

        repository = MessageRepository(applicationContext)

        val messageInput = findViewById<EditText>(R.id.messageInput)
        val sendButton = findViewById<Button>(R.id.sendButton)
        val messagesContainer = findViewById<LinearLayout>(R.id.messagesContainer)
        val messagesScrollView = findViewById<ScrollView>(R.id.messagesScrollView)
        feed = messagesContainer
        val header = ChatDesign.header(findViewById<LinearLayout>(R.id.chatHeader),
            "Mahalliy suhbat", "Faqat shu telefonda") { finish() }
        ChatDesign.composer(messageInput, sendButton)

        val conversationId = intent.getStringExtra("conversationId")
            ?: "default_conversation"

        lifecycleScope.launch {
            try {
                val conversation = ConversationRepository(applicationContext).getConversation(conversationId)
                if (conversation != null) header.identity(conversation.title, "Faqat shu telefonda")
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // The generic local title is retained if metadata cannot be loaded.
            }
        }

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                repository.getMessages(conversationId).collect { messages ->
                    messagesContainer.removeAllViews()

                    if (messages.isEmpty()) ChatDesign.empty(messagesContainer, "Hozircha xabar yo‘q")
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
        ChatDesign.bubble(container, message.text, message.isOutgoing,
            dateFormat.format(Date(message.timestamp)))
    }

    override fun onStop() {
        if (::feed.isInitialized) feed.removeAllViews()
        super.onStop()
    }
}
