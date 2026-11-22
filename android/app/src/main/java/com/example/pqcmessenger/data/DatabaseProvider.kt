package com.example.pqcmessenger.data

import android.content.Context
import androidx.room.Room
import com.example.pqcmessenger.data.migration.MIGRATION_1_2
import com.example.pqcmessenger.data.migration.MIGRATION_2_3

object DatabaseProvider {

    @Volatile
    private var instance: AppDatabase? = null

    fun getDatabase(context: Context): AppDatabase {
        return instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(
                context.applicationContext,
                AppDatabase::class.java,
                "pqc_messenger.db"
            )
                .addMigrations(MIGRATION_1_2, MIGRATION_2_3)
                .build()
                .also { instance = it }
        }
    }
}
