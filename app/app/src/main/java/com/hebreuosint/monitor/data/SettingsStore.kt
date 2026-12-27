package com.hebreuosint.monitor.data

import android.content.Context

/** Simple SharedPreferences wrapper for the app settings. */
class SettingsStore(context: Context) {

    private val prefs = context.applicationContext
        .getSharedPreferences("osint_settings", Context.MODE_PRIVATE)

    var feedUrl: String
        get() = prefs.getString(KEY_FEED_URL, "") ?: ""
        set(value) = prefs.edit().putString(KEY_FEED_URL, value.trim()).apply()

    var autoSync: Boolean
        get() = prefs.getBoolean(KEY_AUTO_SYNC, true)
        set(value) = prefs.edit().putBoolean(KEY_AUTO_SYNC, value).apply()

    var syncIntervalMinutes: Int
        get() = prefs.getInt(KEY_INTERVAL_MIN, 30)
        set(value) = prefs.edit().putInt(KEY_INTERVAL_MIN, value.coerceIn(15, 360)).apply()

    var notifyCritical: Boolean
        get() = prefs.getBoolean(KEY_NOTIFY_CRITICAL, true)
        set(value) = prefs.edit().putBoolean(KEY_NOTIFY_CRITICAL, value).apply()

    var lastSyncAt: Long
        get() = prefs.getLong(KEY_LAST_SYNC_AT, 0L)
        set(value) = prefs.edit().putLong(KEY_LAST_SYNC_AT, value).apply()

    var lastSyncError: String
        get() = prefs.getString(KEY_LAST_ERROR, "") ?: ""
        set(value) = prefs.edit().putString(KEY_LAST_ERROR, value).apply()

    var lastSyncCount: Int
        get() = prefs.getInt(KEY_LAST_COUNT, 0)
        set(value) = prefs.edit().putInt(KEY_LAST_COUNT, value).apply()

    var lastSyncNewCritical: Int
        get() = prefs.getInt(KEY_LAST_NEW_CRITICAL, 0)
        set(value) = prefs.edit().putInt(KEY_LAST_NEW_CRITICAL, value).apply()

    var lastSyncNewCount: Int
        get() = prefs.getInt(KEY_LAST_NEW_COUNT, 0)
        set(value) = prefs.edit().putInt(KEY_LAST_NEW_COUNT, value).apply()

    val hasFeedUrl: Boolean
        get() = feedUrl.isNotBlank()

    companion object {
        const val KEY_FEED_URL = "feed_url"
        const val KEY_AUTO_SYNC = "auto_sync"
        const val KEY_INTERVAL_MIN = "sync_interval_minutes"
        const val KEY_NOTIFY_CRITICAL = "notify_critical"
        const val KEY_LAST_SYNC_AT = "last_sync_at"
        const val KEY_LAST_ERROR = "last_sync_error"
        const val KEY_LAST_COUNT = "last_sync_count"
        const val KEY_LAST_NEW_CRITICAL = "last_sync_new_critical"
        const val KEY_LAST_NEW_COUNT = "last_sync_new_count"
    }
}
