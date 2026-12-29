package com.hebreuosint.monitor.data

import android.content.Context
import org.json.JSONObject

/** Loads the bundled source banks: 163 real X accounts (57 Priority 1 + 106 Priority 2) + verified Hebrew YouTube channels. */
object SourcesRepository {

    @Volatile
    private var cacheX: List<XAccount>? = null

    @Volatile
    private var cacheYt: List<YouTubeChannel>? = null

    fun loadXAccounts(context: Context): List<XAccount> {
        cacheX?.let { return it }
        val result = ArrayList<XAccount>()
        try {
            val text = context.assets.open("sources_x.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
            val root = JSONObject(text)
            val arr = root.optJSONArray("accounts")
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
                        )
                    )
                }
            }
        } catch (e: Exception) {
            // assets missing/corrupt — return whatever we have
        }
        cacheX = result
        return result
    }

    fun loadYouTubeChannels(context: Context): List<YouTubeChannel> {
        cacheYt?.let { return it }
        val result = ArrayList<YouTubeChannel>()
        try {
            val text = context.assets.open("sources_youtube.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
            val root = JSONObject(text)
            val arr = root.optJSONArray("channels")
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val name = o.optString("name", "").trim()
                    val channelId = o.optString("channel_id", "").trim()
                    if (name.isEmpty() && channelId.isEmpty()) continue
                    result.add(
                        YouTubeChannel(
                            name = name,
                            nameFa = o.optString("name_fa", name),
                            handle = o.optString("handle", ""),
                            channelId = channelId,
                            url = o.optString("url", "https://www.youtube.com/channel/$channelId"),
                            category = o.optString("category", "internal"),
                            focusFa = o.optString("focus_fa", ""),
                        )
                    )
                }
            }
        } catch (e: Exception) {
            // assets missing/corrupt
        }
        cacheYt = result
        return result
    }
}
