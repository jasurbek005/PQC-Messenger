package com.example.pqcmessenger.data

import androidx.room.Database
import androidx.room.RoomDatabase

@Database(
    entities = [
        MessageEntity::class,
        ConversationEntity::class,
        ReplayStateEntity::class,
        OutgoingCounterEntity::class,
        SessionJournal::class
    ],
    version = 5,
    exportSchema = false
)
abstract class AppDatabase : RoomDatabase() {

    abstract fun messageDao(): MessageDao

    abstract fun conversationDao(): ConversationDao

    abstract fun replayStateDao(): ReplayStateDao

    abstract fun outgoingCounterDao(): OutgoingCounterDao

    abstract fun sessionJournalDao(): SessionJournalDao
}
