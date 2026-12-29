package com.hebreuosint.monitor.data

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.PrimaryKey

/**
 * Room row for one OSINT feed item.
 * `title` / `summary` keep the ORIGINAL Hebrew text for verification;
 * `titleFa` / `summaryFa` hold the fluent Persian translation shown first.
 * Saved rows survive feed refreshes.
 */
@Entity(tableName = "feed_items")
data class FeedEntity(
    @PrimaryKey val id: String,
    val title: String,
    val summary: String,
    @ColumnInfo(name = "title_fa") val titleFa: String,
    @ColumnInfo(name = "summary_fa") val summaryFa: String,
    @ColumnInfo(name = "note_fa") val noteFa: String,
    @ColumnInfo(name = "claim_status_fa") val claimStatusFa: String,
    @ColumnInfo(name = "review_status_fa") val reviewStatusFa: String,
    @ColumnInfo(name = "translation_source") val translationSource: String,
    @ColumnInfo(name = "source_name") val sourceName: String,
    @ColumnInfo(name = "source_name_fa") val sourceNameFa: String,
    @ColumnInfo(name = "source_type") val sourceType: String,
    val category: String,
    val priority: String,
    @ColumnInfo(name = "published_at") val publishedAt: String,
    @ColumnInfo(name = "published_at_tehran") val publishedAtTehran: String,
    @ColumnInfo(name = "published_at_jalali_fa") val publishedAtJalaliFa: String,
    val url: String,
    @ColumnInfo(name = "thumbnail_url") val thumbnailUrl: String?,
    @ColumnInfo(name = "video_duration") val videoDuration: String?,
    @ColumnInfo(name = "matched_keywords") val matchedKeywords: String,
    @ColumnInfo(name = "is_video") val isVideo: Boolean,
    val saved: Boolean = false,
    @ColumnInfo(name = "saved_at") val savedAt: Long = 0L,
)

/** UI model used by the Compose screens. */
data class FeedItem(
    val id: String,
    val title: String,
    val summary: String,
    val titleFa: String,
    val summaryFa: String,
    val noteFa: String,
    val claimStatusFa: String,
    val reviewStatusFa: String,
    val translationSource: String,
    val sourceName: String,
    val sourceNameFa: String,
    val sourceType: String,
    val category: String,
    val priority: String,
    val publishedAt: String,
    val publishedAtTehran: String,
    val publishedAtJalaliFa: String,
    val url: String,
    val thumbnailUrl: String?,
    val videoDuration: String?,
    val matchedKeywords: List<String>,
    val isVideo: Boolean,
    val saved: Boolean,
    val savedAt: Long,
) {
    /** Persian headline shown prominently on cards (falls back to Hebrew if untranslated). */
    val displayTitle: String get() = titleFa.ifBlank { title }
    /** Persian summary shown under the headline. */
    val displaySummary: String get() = summaryFa.ifBlank { summary }
    /** Persian or original channel/account name. */
    val displaySource: String get() = sourceNameFa.ifBlank { sourceName }
    /** Exact Tehran timestamp (falls back to UTC field). */
    val displayTehran: String get() = publishedAtTehran.ifBlank { publishedAt }
}

fun FeedEntity.toModel(): FeedItem = FeedItem(
    id = id,
    title = title,
    summary = summary,
    titleFa = titleFa,
    summaryFa = summaryFa,
    noteFa = noteFa,
    claimStatusFa = claimStatusFa,
    reviewStatusFa = reviewStatusFa,
    translationSource = translationSource,
    sourceName = sourceName,
    sourceNameFa = sourceNameFa,
    sourceType = sourceType,
    category = category,
    priority = priority,
    publishedAt = publishedAt,
    publishedAtTehran = publishedAtTehran,
    publishedAtJalaliFa = publishedAtJalaliFa,
    url = url,
    thumbnailUrl = thumbnailUrl,
    videoDuration = videoDuration,
    matchedKeywords = matchedKeywords.split('|').filter { it.isNotBlank() },
    isVideo = isVideo,
    saved = saved,
    savedAt = savedAt,
)

/** One real X account from the 163-account two-tier source bank (57 Priority 1 + 106 Priority 2; assets/sources_x.json). */
data class XAccount(
    val handle: String,
    val name: String,
    val url: String,
    val sourceType: String,
    val focus: String,
    val affiliation: String,
    val status: String,
    val lastChecked: String,
    val relevance: String,
    val videoHistory: String,
    val category: String,
    val searchUrlX: String,
)

/** One verified Hebrew/Israeli YouTube channel (assets/sources_youtube.json). */
data class YouTubeChannel(
    val name: String,
    val nameFa: String,
    val handle: String,
    val channelId: String,
    val url: String,
    val category: String,
    val focusFa: String,
)

/** Result of a sync attempt. */
data class SyncResult(
    val ok: Boolean,
    val error: String? = null,
    val count: Int = 0,
    val newCount: Int = 0,
    val newCritical: Int = 0,
    val firstCriticalTitleFa: String? = null,
)

object Categories {
    val labels: Map<String, String> = linkedMapOf(
        "iran" to "ایران و تحولات مرتبط",
        "conflict" to "جنگ و تقابل ایران و اسرائیل",
        "resistance" to "محور مقاومت و جبهه‌های منطقه‌ای",
        "internal" to "بحران‌ها و اختلافات داخلی اسرائیل",
        "intel" to "اطلاعات، جاسوسی و نفوذ",
        "cyber" to "حملات سایبری و هک",
        "expose" to "افشاگری‌ها و گزارش‌های اختصاصی",
    )

    fun label(category: String): String = labels[category] ?: category

    fun shortLabel(category: String): String = when (category) {
        "iran" -> "ایران"
        "conflict" -> "جنگ/تقابل"
        "resistance" -> "محور مقاومت"
        "internal" -> "داخلی اسرائیل"
        "intel" -> "اطلاعات/جاسوسی"
        "cyber" -> "سایبری"
        "expose" -> "افشاگری"
        else -> category
    }
}

object Priorities {
    const val CRITICAL = "critical"
    const val HIGH = "high"
    const val MEDIUM = "medium"
    const val SUPPLEMENTAL = "supplemental"

    val all = listOf(CRITICAL, HIGH, MEDIUM, SUPPLEMENTAL)

    fun emoji(priority: String): String = when (priority) {
        CRITICAL -> "🔴"
        HIGH -> "🟠"
        MEDIUM -> "🟡"
        else -> "⚪"
    }

    fun label(priority: String): String = when (priority) {
        CRITICAL -> "فوق‌العاده مهم و فوری"
        HIGH -> "بسیار مهم"
        MEDIUM -> "مهم"
        else -> "تکمیلی"
    }

    fun shortLabel(priority: String): String = when (priority) {
        CRITICAL -> "فوری"
        HIGH -> "بسیار مهم"
        MEDIUM -> "مهم"
        else -> "تکمیلی"
    }

    fun rank(priority: String): Int = when (priority) {
        CRITICAL -> 4
        HIGH -> 3
        MEDIUM -> 2
        else -> 1
    }
}

object SourceTypes {
    const val YOUTUBE = "youtube"
    const val X = "x"

    val all = listOf(YOUTUBE, X)

    fun label(type: String): String = when (type) {
        YOUTUBE -> "یوتیوب"
        X -> "ایکس"
        else -> type
    }

    fun isSupported(type: String): Boolean = type == YOUTUBE || type == X
}

object TranslationSources {
    fun label(src: String): String = when (src) {
        "gemini" -> "هوش مصنوعی Gemini"
        "groq" -> "هوش مصنوعی Groq"
        "google_free" -> "ترجمهٔ رایگان Google"
        "untranslated" -> "ترجمه‌نشده"
        else -> src
    }
}
