package com.hebreuosint.monitor.util

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import java.net.URLEncoder

/** Helpers to open links, share items and jump to Google Translate. */
object Intents {

    fun openUrl(context: Context, url: String?) {
        if (url.isNullOrBlank()) return
        try {
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
        } catch (e: ActivityNotFoundException) {
            Toast.makeText(context, "مرورگر یا اپ مناسبی پیدا نشد", Toast.LENGTH_SHORT).show()
        } catch (e: Exception) {
            Toast.makeText(context, "باز کردن لینک ناموفق بود", Toast.LENGTH_SHORT).show()
        }
    }

    fun share(context: Context, title: String, url: String) {
        try {
            val send = Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_SUBJECT, title)
                putExtra(Intent.EXTRA_TEXT, "$title\n$url")
            }
            context.startActivity(Intent.createChooser(send, "اشتراک‌گذاری"))
        } catch (e: Exception) {
            Toast.makeText(context, "اشتراک‌گذاری ناموفق بود", Toast.LENGTH_SHORT).show()
        }
    }

    /** Open Google Translate (Hebrew -> Persian) for a headline or URL. */
    fun translate(context: Context, text: String, url: String? = null) {
        val enc = URLEncoder.encode(text.take(1500), "UTF-8")
        val target = if (!url.isNullOrBlank() && url.startsWith("http")) {
            "https://translate.google.com/translate?sl=auto&tl=fa&u=${URLEncoder.encode(url, "UTF-8")}"
        } else {
            "https://translate.google.com/?sl=he&tl=fa&text=$enc&op=translate"
        }
        openUrl(context, target)
    }
}
