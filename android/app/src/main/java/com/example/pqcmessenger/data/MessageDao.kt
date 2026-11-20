package com.example.pqcmessenger.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface MessageDao {

    @Insert
    suspend fun insertMessage(message: MessageEntity): Long

    @Query("""
        SELECT * FROM messages
        WHERE conversationId = :conversationId
        ORDER BY timestamp ASC, id ASC
    """)
    fun getMessages(conversationId: String): Flow<List<MessageEntity>>

    @Query("""
        DELETE FROM messages
        WHERE conversationId = :conversationId
    """)
    suspend fun deleteConversationMessages(conversationId: String)
}
