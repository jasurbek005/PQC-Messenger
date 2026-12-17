package com.example.pqcmessenger.data.migration

import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase

val MIGRATION_1_2 = object : Migration(1, 2) {

    override fun migrate(db: SupportSQLiteDatabase) {

        db.execSQL("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT NOT NULL PRIMARY KEY,
                title TEXT NOT NULL,
                createdAt INTEGER NOT NULL,
                updatedAt INTEGER NOT NULL
            )
        """.trimIndent())

        db.execSQL("""
            INSERT INTO conversations (
                id, title, createdAt, updatedAt
            )
            SELECT
                conversationId,
                'Oldingi suhbat',
                MIN(timestamp),
                MAX(timestamp)
            FROM messages
            GROUP BY conversationId
        """.trimIndent())
    }
}


val MIGRATION_2_3 = object : Migration(2, 3) {

    override fun migrate(db: SupportSQLiteDatabase) {
        db.execSQL("""
            CREATE TABLE IF NOT EXISTS replay_states (
                sessionId TEXT NOT NULL PRIMARY KEY,
                lastCounter INTEGER NOT NULL
            )
        """.trimIndent())
    }
}


val MIGRATION_3_4 = object : Migration(3, 4) {

    override fun migrate(db: SupportSQLiteDatabase) {
        db.execSQL("""
            CREATE TABLE IF NOT EXISTS outgoing_counters (
                sessionId TEXT NOT NULL PRIMARY KEY,
                nextCounter INTEGER NOT NULL
            )
        """.trimIndent())
    }
}

val MIGRATION_4_5 = object : Migration(4, 5) {
    override fun migrate(db: SupportSQLiteDatabase) {
        // No inference from pre-v5 counters: old handles are never reopened.
        db.execSQL("""
            CREATE TABLE pqcm_sessions (
                sessionId TEXT NOT NULL PRIMARY KEY,
                phase TEXT NOT NULL
            )
        """.trimIndent())
    }
}
