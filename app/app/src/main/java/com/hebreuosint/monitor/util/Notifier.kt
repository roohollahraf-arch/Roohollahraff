package com.hebreuosint.monitor.util

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.hebreuosint.monitor.MainActivity
import com.hebreuosint.monitor.R

/** Local notifications for new 🔴 critical items found during sync. */
object Notifier {

    const val CHANNEL_ID = "critical_alerts"
    private const val NOTIF_ID = 1001

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    context.getString(R.string.notification_channel_name),
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = context.getString(R.string.notification_channel_desc)
                }
                nm.createNotificationChannel(channel)
            }
        }
    }

    fun notifyCritical(context: Context, count: Int, firstTitleFa: String? = null) {
        if (count <= 0) return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        ensureChannel(context)
        val intent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pi = PendingIntent.getActivity(
            context, 0, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val faCount = TimeFormat.toFaDigits(count.toString())
        val notif = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setContentTitle("🔴 $faCount مورد فوری جدید — رصد عبری · ایکس و یوتیوب")
            .setContentText(
                firstTitleFa?.takeIf { it.isNotBlank() }?.take(120)
                    ?: "موارد فوری تازه در فید ایکس و یوتیوب دریافت شد"
            )
            .setStyle(androidx.core.app.NotificationCompat.BigTextStyle().bigText(
                firstTitleFa?.takeIf { it.isNotBlank() }?.take(240)
                    ?: "موارد فوری تازه در فید ایکس و یوتیوب دریافت شد"
            ))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(pi)
            .build()
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        try {
            nm.notify(NOTIF_ID, notif)
        } catch (e: SecurityException) {
            // permission revoked between check and notify
        }
    }
}
