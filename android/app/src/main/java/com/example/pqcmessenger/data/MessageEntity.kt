package com.example.pqcmessenger.data

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "messages")
data class MessageEntity(
    @PrimaryKey(autoGenerate = true)
    val id: Long = 0,
    val conversationId: String,
    val encryptedContent: ByteArray,
    val isOutgoing: Boolean,
    val timestamp: Long = System.currentTimeMillis()
)
