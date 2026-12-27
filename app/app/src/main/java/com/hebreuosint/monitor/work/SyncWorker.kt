package com.hebreuosint.monitor.work

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.hebreuosint.monitor.data.AppDatabase
import com.hebreuosint.monitor.data.Repository
import com.hebreuosint.monitor.data.SettingsStore
import com.hebreuosint.monitor.util.Notifier
import java.util.concurrent.TimeUnit

/** Background sync worker: pulls the GitHub-hosted feed.json and stores it in Room. */
class SyncWorker(appContext: Context, params: WorkerParameters) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val ctx = applicationContext
        val settings = SettingsStore(ctx)
        val url = settings.feedUrl
        if (url.isBlank()) {
            // Nothing configured yet — app uses the bundled snapshot; no error.
            return Result.success()
        }
        val repo = Repository(ctx, AppDatabase.get(ctx))
        val res = repo.syncFromUrl(url)
        return if (res.ok) {
            settings.lastSyncAt = System.currentTimeMillis()
            settings.lastSyncError = ""
            settings.lastSyncCount = res.count
            settings.lastSyncNewCount = res.newCount
            settings.lastSyncNewCritical = res.newCritical
            if (settings.notifyCritical && res.newCritical > 0) {
                Notifier.notifyCritical(ctx, res.newCritical, res.firstCriticalTitleFa)
            }
            Result.success()
        } else {
            settings.lastSyncError = res.error ?: "خطای ناشناخته"
            Result.retry()
        }
    }

    companion object {
        const val UNIQUE_NAME = "hebrew_osint_periodic_sync"

        fun schedule(context: Context, minutes: Int) {
            val req = PeriodicWorkRequestBuilder<SyncWorker>(minutes.coerceAtLeast(15).toLong(), TimeUnit.MINUTES)
                .setConstraints(
                    Constraints.Builder()
                        .setRequiredNetworkType(NetworkType.CONNECTED)
                        .build()
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 1, TimeUnit.MINUTES)
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                UNIQUE_NAME,
                ExistingPeriodicWorkPolicy.UPDATE,
                req
            )
        }

        fun cancel(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(UNIQUE_NAME)
        }

        fun syncNow(context: Context) {
            val req = OneTimeWorkRequestBuilder<SyncWorker>()
                .setConstraints(
                    Constraints.Builder()
                        .setRequiredNetworkType(NetworkType.CONNECTED)
                        .build()
                )
                .build()
            WorkManager.getInstance(context).enqueue(req)
        }
    }
}
