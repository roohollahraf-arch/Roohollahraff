package com.hebreuosint.monitor.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * Loads the bundled source bank: 163 real X accounts (57 Priority 1 + 106 Priority 2).
 *
 * v1.3.0: also keeps a live copy of `collector/sources_x.json` from the GitHub repo in the
 * app's private files directory. On first launch / when offline the bundled
 * `assets/sources_x.json` (same 163 accounts) is used; a successful live sync replaces the
 * cached copy so the two new priority tabs always show the most recent directory.
 */
object SourcesRepository {

    private const val ASSET_NAME = "sources_x.json"
    private const val CACHE_NAME = "sources_x_live.json"
    const val LIVE_URL =
        "https://raw.githubusercontent.com/roohollahraf-arch/Roohollahraff/main/collector/sources_x.json"

    @Volatile
    private var cacheX: List<XAccount>? = null

    @Volatile
    var lastLiveSyncedAt: Long = 0L
        private set

    fun loadXAccounts(context: Context): List<XAccount> {
        cacheX?.let { return it }
        val result = ArrayList<XAccount>()
        // Prefer the last successfully synced live copy, fall back to the bundled asset.
        val texts = ArrayList<String>()
        try {
            val f = File(context.filesDir, CACHE_NAME)
            if (f.exists() && f.length() > 0) texts.add(f.readText(Charsets.UTF_8))
        } catch (e: Exception) {
            // ignore broken cache — asset below is the fallback
        }
        try {
            texts.add(context.assets.open(ASSET_NAME).bufferedReader(Charsets.UTF_8).use { it.readText() })
        } catch (e: Exception) {
            // assets missing/corrupt — return whatever we have
        }
        for (t in texts) {
            val parsed = parseAccounts(t)
            if (parsed.isNotEmpty()) {
                result.addAll(parsed)
                break
            }
        }
        cacheX = result
        return result
    }

    /** Parse a sources_x.json document (assets or collector) into XAccount rows. */
    fun parseAccounts(text: String): List<XAccount> {
        val result = ArrayList<XAccount>()
        try {
            val root = JSONObject(text)
            val arr: JSONArray? = root.optJSONArray("accounts")
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val handle = o.optString("handle", "").trim().removePrefix("@")
                    if (handle.isEmpty()) continue
                    result.add(
                        XAccount(
                            handle = handle,
                            name = o.optString("name", "@$handle"),
                            url = o.optString("url", "https://x.com/$handle"),
                            sourceType = o.optString("source_type", ""),
                            focus = o.optString("focus", ""),
                            affiliation = o.optString("affiliation", ""),
                            status = o.optString("status", "فعال"),
                            lastChecked = o.optString("last_checked", ""),
                            relevance = o.optString("relevance", ""),
                            videoHistory = o.optString("video_history", ""),
                            category = o.optString("category", "internal"),
                            searchUrlX = o.optString(
                                "search_url_x",
                                "https://x.com/search?q=from%3A$handle%20filter%3Avideos&src=typed_query&f=live"
                            ),
                            priorityTier = o.optInt("priority_tier", 0),
                            subCategory = o.optString("sub_category", ""),
                            lifecycleStatus = o.optString("lifecycle_status", "ACTIVE"),
                            offLocked = o.optBoolean("off_locked", false),
                        )
                    )
                }
            }
        } catch (e: Exception) {
            // malformed JSON — caller falls back to the bundled asset
        }
        return result
    }

    /**
     * Fetches the live `collector/sources_x.json` from GitHub (blocking; call on Dispatchers.IO).
     * On success saves a private cache copy and refreshes the in-memory list.
     * Returns the refreshed accounts, or null when offline / invalid.
     */
    fun syncLiveAccounts(context: Context): List<XAccount>? {
        var conn: HttpURLConnection? = null
        try {
            conn = (URL(LIVE_URL).openConnection() as HttpURLConnection).apply {
                connectTimeout = 12_000
                readTimeout = 20_000
                requestMethod = "GET"
                instanceFollowRedirects = true
                setRequestProperty("Accept", "application/json, text/plain, */*")
                setRequestProperty("User-Agent", "HebrewOSINTMonitorApp/3.0")
            }
            val code = conn.responseCode
            if (code !in 200..299) return null
            val body = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            val parsed = parseAccounts(body)
            val tier1 = parsed.count { it.priorityTier == 1 }
            val tier2 = parsed.count { it.priorityTier == 2 }
            // sanity guard: never replace a good 163-account directory with a partial/broken response
            if (parsed.size < 100 || tier1 < 40 || tier2 < 80) return null
            try {
                val tmp = File(context.filesDir, "$CACHE_NAME.tmp")
                tmp.writeText(body, Charsets.UTF_8)
                val dst = File(context.filesDir, CACHE_NAME)
                if (dst.exists()) dst.delete()
                if (!tmp.renameTo(dst)) {
                    dst.writeText(body, Charsets.UTF_8)
                    tmp.delete()
                }
                lastLiveSyncedAt = System.currentTimeMillis()
            } catch (e: Exception) {
                // cache write failed — keep the in-memory refresh anyway
            }
            cacheX = parsed
            return parsed
        } catch (e: Exception) {
            return null
        } finally {
            try {
                conn?.disconnect()
            } catch (e: Exception) {
            }
        }
    }
}
