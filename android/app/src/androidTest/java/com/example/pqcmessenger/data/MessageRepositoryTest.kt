package com.example.pqcmessenger.data

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class MessageRepositoryTest {

    private val context: Context
        get() = InstrumentationRegistry
            .getInstrumentation().targetContext

    @Test
    fun saveAndReadMessage() = runBlocking {
        val repository = MessageRepository(context)
        val conversationId = UUID.randomUUID().toString()

        try {
            repository.saveMessage(
                conversationId,
                "Salom PQC Messenger!",
                true
            )

            val messages = repository
                .getMessages(conversationId).first()

            assertEquals(1, messages.size)
            assertEquals(
                "Salom PQC Messenger!",
                messages[0].text
            )
            assertTrue(messages[0].isOutgoing)
        } finally {
            repository.deleteConversation(conversationId)
        }
    }

    @Test
    fun databaseStoresEncryptedContent() = runBlocking {
        val repository = MessageRepository(context)
        val dao = DatabaseProvider.getDatabase(context).messageDao()
        val conversationId = UUID.randomUUID().toString()
        val plaintext = "Maxfiy xabar 123"

        try {
            repository.saveMessage(
                conversationId,
                plaintext,
                true
            )

            val stored = dao.getMessages(conversationId).first()

            assertEquals(1, stored.size)
            assertFalse(
                stored[0].encryptedContent.contentEquals(
                    plaintext.toByteArray(Charsets.UTF_8)
                )
            )
            assertTrue(stored[0].encryptedContent.size > 12)
        } finally {
            repository.deleteConversation(conversationId)
        }
    }

    @Test
    fun deleteConversationMessages() = runBlocking {
        val repository = MessageRepository(context)
        val conversationId = UUID.randomUUID().toString()

        try {
            repository.saveMessage(
                conversationId,
                "O'chiriladigan xabar",
                true
            )

            repository.deleteConversation(conversationId)

            val messages = repository
                .getMessages(conversationId).first()

            assertTrue(messages.isEmpty())
        } finally {
            repository.deleteConversation(conversationId)
        }
    }
}
