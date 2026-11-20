package com.example.pqcmessenger.data

import android.content.Context
import com.example.pqcmessenger.crypto.LocalEncryption
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext

data class ChatMessage(
    val id: Long,
    val conversationId: String,
    val text: String,
    val isOutgoing: Boolean,
    val timestamp: Long
)

class MessageRepository(context: Context) {

    private val dao = DatabaseProvider
        .getDatabase(context)
        .messageDao()

    private val encryption = LocalEncryption()

    suspend fun saveMessage(
        conversationId: String,
        text: String,
        isOutgoing: Boolean
    ): Long = withContext(Dispatchers.IO) {
        val encrypted = encryption.encrypt(
            text.toByteArray(Charsets.UTF_8)
        )

        dao.insertMessage(
            MessageEntity(
                conversationId = conversationId,
                encryptedContent = encrypted,
                isOutgoing = isOutgoing
            )
        )
    }

    fun getMessages(
        conversationId: String
    ): Flow<List<ChatMessage>> {
        return dao.getMessages(conversationId).map { messages ->
            withContext(Dispatchers.IO) {
                messages.map { message ->
                    ChatMessage(
                        id = message.id,
                        conversationId = message.conversationId,
                        text = encryption.decrypt(
                            message.encryptedContent
                        ).toString(Charsets.UTF_8),
                        isOutgoing = message.isOutgoing,
                        timestamp = message.timestamp
                    )
                }
            }
        }
    }

    suspend fun deleteConversation(
        conversationId: String
    ) = withContext(Dispatchers.IO) {
        dao.deleteConversationMessages(conversationId)
    }
}
