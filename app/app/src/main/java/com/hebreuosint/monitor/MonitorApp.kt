package com.hebreuosint.monitor

import android.app.Application
import com.hebreuosint.monitor.data.SettingsStore
import com.hebreuosint.monitor.util.Notifier
import com.hebreuosint.monitor.work.SyncWorker

class MonitorApp : Application() {

    override fun onCreate() {
        super.onCreate()
        Notifier.ensureChannel(this)
        val settings = SettingsStore(this)
        if (settings.autoSync) {
            SyncWorker.schedule(this, settings.syncIntervalMinutes)
        }
    }
}
