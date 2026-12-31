package com.hebreuosint.monitor.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Talks to the GitHub-hosted collector output (data/feed.json — X only, Persian-first)
 * and stores it in Room. Works completely offline between syncs; the bundled
 * assets/feed_snapshot.json gives the app a ready-to-read dataset on first launch.
 */
class Repository(private val context: Context, db: AppDatabase) {

    private val dao = db.feedDao()

    /** Seed the DB from the bundled snapshot only when the DB is empty. */
    suspend fun seedFromAssetsIfEmpty(): Int = withContext(Dispatchers.IO) {
        if (dao.count() > 0) return@withContext 0
        val json = try {
            context.assets.open("feed_snapshot.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (e: Exception) {
            return@withContext 0
        }
        val items = parseFeed(json)
        if (items.isEmpty()) return@withContext 0
        dao.clearUnsaved()
        dao.upsert(items)
        items.size
    }

    /** Always (re)load the bundled snapshot into the DB (saved items are preserved). */
    suspend fun loadBundledSnapshot(): Int = withContext(Dispatchers.IO) {
        val json = try {
            context.assets.open("feed_snapshot.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (e: Exception) {
            return@withContext 0
        }
        val items = parseFeed(json)
        if (items.isEmpty()) return@withContext 0
        val savedMap = dao.getSaved().associateBy { it.id }
        val merged = items.map { e ->
            val s = savedMap[e.id]
            if (s != null) e.copy(saved = true, savedAt = s.savedAt) else e
        }
        dao.clearUnsaved()
        dao.upsert(merged)
        merged.size
    }

    suspend fun syncFromUrl(rawUrl: String): SyncResult = withContext(Dispatchers.IO) {
        val url = normalizeUrl(rawUrl)
        if (url.isBlank()) return@withContext SyncResult(false, "آدرس آرشیو GitHub وارد نشده است")
        try {
            val body = httpGet(url)
            val parsed = parseFeed(body)
            if (parsed.isEmpty()) {
                return@withContext SyncResult(false, "فید خالی بود یا فرمت آن قابل خواندن نبود")
            }
            val prevIds = dao.getAll().map { it.id }.toSet()
            val savedMap = dao.getSaved().associateBy { it.id }
            val merged = parsed.map { e ->
                val s = savedMap[e.id]
                if (s != null) e.copy(saved = true, savedAt = s.savedAt) else e
            }
            val newCriticalItems = merged.filter { it.priority == Priorities.CRITICAL && it.id !in prevIds }
            val newCritical = newCriticalItems.size
            val newCount = merged.count { it.id !in prevIds }
            val firstCriticalTitleFa = newCriticalItems
                .firstOrNull { it.titleFa.isNotBlank() }?.titleFa
                ?: newCriticalItems.firstOrNull()?.title
            dao.clearUnsaved()
            dao.upsert(merged)
            SyncResult(true, null, merged.size, newCount, newCritical, firstCriticalTitleFa)
        } catch (e: Exception) {
            SyncResult(false, e.message ?: e.javaClass.simpleName)
        }
    }

    private fun httpGet(url: String): String {
        var conn: HttpURLConnection? = null
        try {
            conn = (URL(url).openConnection() as HttpURLConnection)
            conn.connectTimeout = 20_000
            conn.readTimeout = 30_000
            conn.requestMethod = "GET"
            conn.instanceFollowRedirects = true
            conn.setRequestProperty("Accept", "application/json, text/plain, */*")
            conn.setRequestProperty("User-Agent", "HebrewOSINTMonitorApp/2.0")
            val code = conn.responseCode
            if (code !in 200..299) throw IllegalStateException("HTTP $code")
            return conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        } finally {
            conn?.disconnect()
        }
    }

    companion object {
        private val repoTail = Regex("^(?:https?://)?(?:www\\.)?github\\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/.*)?$")
        private val shorthand = Regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

        /** Accepts: full raw URL, github.com/owner/repo, or owner/repo shorthand. */
        fun normalizeUrl(raw: String): String {
            var u = raw.trim()
            if (u.isBlank()) return ""
            val looksLikeRepoShorthand = shorthand.matches(u) &&
                !u.substringBefore('/').contains('.') &&
                !u.endsWith(".json") &&
                !u.endsWith(".xml")
            if (looksLikeRepoShorthand) {
                u = "https://raw.githubusercontent.com/$u/main/data/feed.json"
            } else {
                val m = repoTail.matchEntire(u)
                if (m != null && !u.contains("raw.githubusercontent.com")) {
                    u = "https://raw.githubusercontent.com/${m.groupValues[1]}/${m.groupValues[2]}/main/data/feed.json"
                }
            }
            if (u.startsWith("http://")) u = "https://" + u.removePrefix("http://")
            if ((u.contains("githubusercontent.com") || u.contains("github.io")) && !u.contains("?")) {
                u = "$u?t=${System.currentTimeMillis() / 30_000}"
            }
            return u
        }

        private fun optNullableString(o: JSONObject, key: String): String? {
            if (!o.has(key) || o.isNull(key)) return null
            val v = o.optString(key, "")
            return if (v.isBlank() || v == "null") null else v
        }

        private fun optText(o: JSONObject, key: String): String {
            if (!o.has(key) || o.isNull(key)) return ""
            val v = o.optString(key, "").trim()
            return if (v == "null") "" else v
        }

        private fun optInt(o: JSONObject, key: String): Int {
            if (!o.has(key) || o.isNull(key)) return 0
            return try { o.optInt(key, 0) } catch (e: Exception) { 0 }
        }

        private fun optRubric(o: JSONObject): String {
            val arr = o.optJSONArray("rubric") ?: return ""
            val out = ArrayList<String>()
            for (i in 0 until arr.length()) {
                try { out.add(arr.optInt(i, 0).toString()) } catch (e: Exception) { }
            }
            return out.joinToString("|")
        }

        private fun optBool(o: JSONObject, key: String): Boolean {
            if (!o.has(key) || o.isNull(key)) return false
            return o.optBoolean(key, false)
        }

        /** Parse a feed.json document into Room entities. ONLY source_type == "x" items are accepted. */
        fun parseFeed(json: String): List<FeedEntity> {
            val out = ArrayList<FeedEntity>()
            val root = try {
                JSONObject(json)
            } catch (e: Exception) {
                return out
            }
            val arr: JSONArray = root.optJSONArray("items") ?: return out
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                val id = o.optString("id", "").trim()
                val url = o.optString("url", "").trim()
                if (id.isEmpty() || url.isEmpty()) continue
                val sourceType = o.optString("source_type", SourceTypes.X).trim().lowercase()
                if (!SourceTypes.isSupported(sourceType)) continue
                val kws = ArrayList<String>()
                val kwArr = o.optJSONArray("matched_keywords")
                if (kwArr != null) {
                    for (j in 0 until kwArr.length()) {
                        val k = kwArr.optString(j, "")
                        if (k.isNotBlank()) kws.add(k)
                    }
                }
                val title = o.optString("title", "").trim()
                val summary = o.optString("summary", "").trim()
                val titleFa = optText(o, "title_fa").ifEmpty { title.ifEmpty { summary.take(120) } }
                val summaryFa = optText(o, "summary_fa")
                val sourceName = o.optString("source_name", "منبع").trim().ifEmpty { "منبع" }
                val sourceNameFa = optText(o, "source_name_fa").ifEmpty { sourceName }
                val publishedAt = o.optString("published_at", "").trim()
                val publishedTehran = optText(o, "published_at_tehran")
                out.add(
                    FeedEntity(
                        id = id,
                        title = if (title.isEmpty()) summary.take(120) else title,
                        summary = summary,
                        titleFa = titleFa,
                        summaryFa = summaryFa,
                        noteFa = optText(o, "note_fa"),
                        claimStatusFa = optText(o, "claim_status_fa"),
                        reviewStatusFa = optText(o, "review_status_fa"),
                        translationSource = optText(o, "translation_source").ifEmpty { "untranslated" },
                        sourceName = sourceName,
                        sourceNameFa = sourceNameFa,
                        sourceType = sourceType,
                        category = o.optString("category", "internal").trim(),
                        priority = o.optString("priority", "supplemental").trim().lowercase(),
                        publishedAt = publishedAt,
                        publishedAtTehran = publishedTehran,
                        publishedAtJalaliFa = optText(o, "published_at_jalali_fa"),
                        url = url,
                        thumbnailUrl = optNullableString(o, "thumbnail_url"),
                        videoDuration = optNullableString(o, "video_duration"),
                        matchedKeywords = kws.joinToString("|"),
                        isVideo = o.optBoolean("is_video", true),
                        editorialGroup = optText(o, "editorial_group"),
                        editorialGroupLabelFa = optText(o, "editorial_group_label_fa"),
                        coreFamily = optText(o, "core_family"),
                        coreFamilyLabelFa = optText(o, "core_family_label_fa"),
                        narrativeAngle = optText(o, "narrative_angle"),
                        narrativeAngleLabelFa = optText(o, "narrative_angle_label_fa"),
                        finalScore = optInt(o, "final_score"),
                        semanticScore = optInt(o, "semantic_score"),
                        lexicalScore = optInt(o, "lexical_score"),
                        refMatchScore = optInt(o, "ref_match_score"),
                        refId = optInt(o, "ref_id"),
                        refTitleFa = optText(o, "ref_title_fa"),
                        refDiffFa = optText(o, "ref_diff_fa"),
                        rubric = optRubric(o),
                        coverage = optText(o, "coverage"),
                        coverageLabelFa = optText(o, "coverage_label_fa"),
                        coverageNoteFa = optText(o, "coverage_note_fa"),
                        editorialStatus = optText(o, "editorial_status"),
                        editorialStatusLabelFa = optText(o, "editorial_status_label_fa"),
                        confidence = optText(o, "confidence"),
                        confidenceLabelFa = optText(o, "confidence_label_fa"),
                        urgency = optText(o, "urgency"),
                        urgencyLabelFa = optText(o, "urgency_label_fa"),
                        claimId = optText(o, "claim_id"),
                        evolutionLabel = optText(o, "evolution_label"),
                        cautionFa = optText(o, "caution_fa"),
                        attributionFa = optText(o, "attribution_fa"),
                        eventStatusFa = optText(o, "event_status_fa"),
                        twoLevelNoteFa = optText(o, "two_level_note_fa"),
                        origin = optText(o, "origin"),
                        duplicate = optBool(o, "duplicate"),
                    )
                )
            }
            return out
        }
    }
}
