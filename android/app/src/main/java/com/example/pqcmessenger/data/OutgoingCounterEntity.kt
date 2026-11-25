package com.example.pqcmessenger.data

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "outgoing_counters")
data class OutgoingCounterEntity(
    @PrimaryKey
    val sessionId: String,
    val nextCounter: Long
)
