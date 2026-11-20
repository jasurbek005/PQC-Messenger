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

class ChatActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_chat)

        val messageInput = findViewById<EditText>(R.id.messageInput)
        val sendButton = findViewById<Button>(R.id.sendButton)
        val messagesContainer = findViewById<LinearLayout>(R.id.messagesContainer)
        val messagesScrollView = findViewById<ScrollView>(R.id.messagesScrollView)

        sendButton.setOnClickListener {
            val message = messageInput.text.toString().trim()

            if (message.isEmpty()) {
                Toast.makeText(this, "Xabar yozing", Toast.LENGTH_SHORT).show()
            } else {
                val bubble = TextView(this).apply {
                    text = message
                    textSize = 16f
                    setTextColor(Color.WHITE)
                    setPadding(32, 20, 32, 20)

                    background = GradientDrawable().apply {
                        setColor(Color.rgb(37, 99, 235))
                        cornerRadius = 24f
                    }
                }

                val params = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply {
                    gravity = Gravity.END
                    setMargins(40, 8, 8, 8)
                }

                messagesContainer.addView(bubble, params)
                messageInput.text.clear()

                messagesScrollView.post {
                    messagesScrollView.fullScroll(ScrollView.FOCUS_DOWN)
                }
            }
        }
    }
}
