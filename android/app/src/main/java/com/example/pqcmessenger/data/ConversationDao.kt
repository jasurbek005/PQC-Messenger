package com.example.pqcmessenger.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.Query
import androidx.room.Update
import kotlinx.coroutines.flow.Flow

@Dao
interface ConversationDao {

    @Insert
    suspend fun insertConversation(
        conversation: ConversationEntity
    )

    @Query("""
        SELECT * FROM conversations
        ORDER BY updatedAt DESC
    """)
    fun getAllConversations(): Flow<List<ConversationEntity>>

    @Query("""
        SELECT * FROM conversations
        WHERE id = :conversationId
        LIMIT 1
    """)
    suspend fun getConversationById(
        conversationId: String
    ): ConversationEntity?

    @Update
    suspend fun updateConversation(
        conversation: ConversationEntity
    )

    @Query("""
        DELETE FROM conversations
        WHERE id = :conversationId
    """)
    suspend fun deleteConversation(
        conversationId: String
    )
}
