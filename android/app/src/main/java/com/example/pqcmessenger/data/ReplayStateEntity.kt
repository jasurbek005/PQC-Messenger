package com.example.pqcmessenger.data

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "replay_states")
data class ReplayStateEntity(
    @PrimaryKey
    val sessionId: String,
    val lastCounter: Long
)
