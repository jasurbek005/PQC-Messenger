package com.example.pqcmessenger.data

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ConversationRepositoryTest {

    private val context: Context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext

    @Test
    fun deletingOneConversationPreservesAnother() = runBlocking {
        val conversations = ConversationRepository(context)
        val messages = MessageRepository(context)
        val database = DatabaseProvider.getDatabase(context)

        val firstId = conversations.createConversation("Delete Test A")
        var secondId: String? = null

        try {
            secondId = conversations.createConversation("Delete Test B")

            messages.saveMessage(firstId, "Secret A", true)
            messages.saveMessage(secondId, "Secret B", true)

            conversations.deleteConversation(firstId)

            assertNull(conversations.getConversation(firstId))

            assertTrue(
                database.messageDao()
                    .getMessages(firstId)
                    .first()
                    .isEmpty()
            )

            assertNotNull(conversations.getConversation(secondId))

            val remainingMessages = messages
                .getMessages(secondId)
                .first()

            assertEquals(1, remainingMessages.size)
            assertEquals("Secret B", remainingMessages[0].text)

        } finally {
            conversations.deleteConversation(firstId)
            secondId?.let {
                conversations.deleteConversation(it)
            }
        }
    }
}
