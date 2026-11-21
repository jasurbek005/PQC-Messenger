package com.example.pqcmessenger.data

import android.content.Context
import androidx.room.withTransaction
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import java.util.UUID

class ConversationRepository(context: Context) {

    private val database = DatabaseProvider.getDatabase(context)

    private val dao = database.conversationDao()

    private val messageDao = database.messageDao()

    fun getAllConversations(): Flow<List<ConversationEntity>> {
        return dao.getAllConversations()
    }

    suspend fun createConversation(title: String): String =
        withContext(Dispatchers.IO) {
            val id = UUID.randomUUID().toString()

            dao.insertConversation(
                ConversationEntity(
                    id = id,
                    title = title
                )
            )

            id
        }

    suspend fun getConversation(id: String): ConversationEntity? =
        withContext(Dispatchers.IO) {
            dao.getConversationById(id)
        }

    suspend fun renameConversation(id: String, title: String) =
        withContext(Dispatchers.IO) {
            val conversation = dao.getConversationById(id)
                ?: return@withContext

            dao.updateConversation(
                conversation.copy(
                    title = title,
                    updatedAt = System.currentTimeMillis()
                )
            )
        }

    suspend fun deleteConversation(id: String) =
        withContext(Dispatchers.IO) {
            database.withTransaction {
                messageDao.deleteConversationMessages(id)
                dao.deleteConversation(id)
            }
        }
}
