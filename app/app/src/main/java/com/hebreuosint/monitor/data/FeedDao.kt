package com.hebreuosint.monitor.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface FeedDao {

    @Query("SELECT * FROM feed_items ORDER BY published_at DESC")
    fun observeAll(): Flow<List<FeedEntity>>

    @Query("SELECT * FROM feed_items WHERE saved = 1 ORDER BY saved_at DESC")
    fun observeSaved(): Flow<List<FeedEntity>>

    @Query("SELECT * FROM feed_items")
    suspend fun getAll(): List<FeedEntity>

    @Query("SELECT * FROM feed_items WHERE saved = 1")
    suspend fun getSaved(): List<FeedEntity>

    @Query("SELECT COUNT(*) FROM feed_items")
    suspend fun count(): Int

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(items: List<FeedEntity>)

    @Query("DELETE FROM feed_items WHERE saved = 0")
    suspend fun clearUnsaved()

    @Query("UPDATE feed_items SET saved = :saved, saved_at = :savedAt WHERE id = :id")
    suspend fun setSaved(id: String, saved: Boolean, savedAt: Long)

    @Query("SELECT * FROM feed_items WHERE id = :id LIMIT 1")
    suspend fun findById(id: String): FeedEntity?
}
