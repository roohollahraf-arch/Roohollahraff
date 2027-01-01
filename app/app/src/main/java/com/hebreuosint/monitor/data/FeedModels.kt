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
    // ---- v1.2.0 editorial radar fields (defaults keep old snapshots working) ----
    @ColumnInfo(name = "editorial_group") val editorialGroup: String = "",
    @ColumnInfo(name = "editorial_group_label_fa") val editorialGroupLabelFa: String = "",
    @ColumnInfo(name = "core_family") val coreFamily: String = "",
    @ColumnInfo(name = "core_family_label_fa") val coreFamilyLabelFa: String = "",
    @ColumnInfo(name = "narrative_angle") val narrativeAngle: String = "",
    @ColumnInfo(name = "narrative_angle_label_fa") val narrativeAngleLabelFa: String = "",
    @ColumnInfo(name = "final_score") val finalScore: Int = 0,
    @ColumnInfo(name = "semantic_score") val semanticScore: Int = 0,
    @ColumnInfo(name = "lexical_score") val lexicalScore: Int = 0,
    @ColumnInfo(name = "ref_match_score") val refMatchScore: Int = 0,
    @ColumnInfo(name = "ref_id") val refId: Int = 0,
    @ColumnInfo(name = "ref_title_fa") val refTitleFa: String = "",
    @ColumnInfo(name = "ref_diff_fa") val refDiffFa: String = "",
    @ColumnInfo(name = "rubric") val rubric: String = "",
    @ColumnInfo(name = "coverage") val coverage: String = "",
    @ColumnInfo(name = "coverage_label_fa") val coverageLabelFa: String = "",
    @ColumnInfo(name = "coverage_note_fa") val coverageNoteFa: String = "",
    @ColumnInfo(name = "editorial_status") val editorialStatus: String = "",
    @ColumnInfo(name = "editorial_status_label_fa") val editorialStatusLabelFa: String = "",
    @ColumnInfo(name = "confidence") val confidence: String = "",
    @ColumnInfo(name = "confidence_label_fa") val confidenceLabelFa: String = "",
    @ColumnInfo(name = "urgency") val urgency: String = "",
    @ColumnInfo(name = "urgency_label_fa") val urgencyLabelFa: String = "",
    @ColumnInfo(name = "claim_id") val claimId: String = "",
    @ColumnInfo(name = "evolution_label") val evolutionLabel: String = "",
    @ColumnInfo(name = "caution_fa") val cautionFa: String = "",
    @ColumnInfo(name = "attribution_fa") val attributionFa: String = "",
    @ColumnInfo(name = "event_status_fa") val eventStatusFa: String = "",
    @ColumnInfo(name = "two_level_note_fa") val twoLevelNoteFa: String = "",
    @ColumnInfo(name = "origin") val origin: String = "",
    @ColumnInfo(name = "duplicate") val duplicate: Boolean = false,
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
    // ---- v1.2.0 editorial radar fields ----
    val editorialGroup: String = "",
    val editorialGroupLabelFa: String = "",
    val coreFamily: String = "",
    val coreFamilyLabelFa: String = "",
    val narrativeAngle: String = "",
    val narrativeAngleLabelFa: String = "",
    val finalScore: Int = 0,
    val semanticScore: Int = 0,
    val lexicalScore: Int = 0,
    val refMatchScore: Int = 0,
    val refId: Int = 0,
    val refTitleFa: String = "",
    val refDiffFa: String = "",
    val rubric: List<Int> = emptyList(),
    val coverage: String = "",
    val coverageLabelFa: String = "",
    val coverageNoteFa: String = "",
    val editorialStatus: String = "",
    val editorialStatusLabelFa: String = "",
    val confidence: String = "",
    val confidenceLabelFa: String = "",
    val urgency: String = "",
    val urgencyLabelFa: String = "",
    val claimId: String = "",
    val evolutionLabel: String = "",
    val cautionFa: String = "",
    val attributionFa: String = "",
    val eventStatusFa: String = "",
    val twoLevelNoteFa: String = "",
    val origin: String = "",
    val duplicate: Boolean = false,
) {
    /** Persian headline shown prominently on cards (falls back to Hebrew if untranslated). */
    val displayTitle: String get() = titleFa.ifBlank { title }
    /** Persian summary shown under the headline. */
    val displaySummary: String get() = summaryFa.ifBlank { summary }
    /** Persian or original channel/account name. */
    val displaySource: String get() = sourceNameFa.ifBlank { sourceName }
    /** Exact Tehran timestamp (falls back to UTC field). */
    val displayTehran: String get() = publishedAtTehran.ifBlank { publishedAt }
    /** v1.2.0: true when the editorial engine marked it as selected/active. */
    val isEditorialActive: Boolean get() = editorialStatus.equals("ACTIVE", ignoreCase = true)
    val isEditorialReview: Boolean get() = editorialStatus.equals("REVIEW", ignoreCase = true)
    val hasEditorial: Boolean get() = editorialGroup.isNotBlank() || editorialStatus.isNotBlank() || finalScore > 0
    /** v1.3.0: lowercase X handle parsed from the post URL (https://x.com/<handle>/status/<id>). */
    val authorHandle: String get() = handleFromXUrl(url)
}

/** v1.3.0: extracts the lowercase author handle from an X/Twitter status URL; "" when not parseable. */
fun handleFromXUrl(url: String): String {
    val m = Regex("^https?://(?:www\\.)?(?:x|twitter)\\.com/([^/]+)/status/", RegexOption.IGNORE_CASE)
        .find(url.trim()) ?: return ""
    val h = m.groupValues[1].trim().lowercase()
    if (h.isEmpty() || h == "i" || h == "web" || h == "intent") return ""
    return h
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
    editorialGroup = editorialGroup,
    editorialGroupLabelFa = editorialGroupLabelFa,
    coreFamily = coreFamily,
    coreFamilyLabelFa = coreFamilyLabelFa,
    narrativeAngle = narrativeAngle,
    narrativeAngleLabelFa = narrativeAngleLabelFa,
    finalScore = finalScore,
    semanticScore = semanticScore,
    lexicalScore = lexicalScore,
    refMatchScore = refMatchScore,
    refId = refId,
    refTitleFa = refTitleFa,
    refDiffFa = refDiffFa,
    rubric = rubric.split('|').mapNotNull { it.trim().toIntOrNull() },
    coverage = coverage,
    coverageLabelFa = coverageLabelFa,
    coverageNoteFa = coverageNoteFa,
    editorialStatus = editorialStatus,
    editorialStatusLabelFa = editorialStatusLabelFa,
    confidence = confidence,
    confidenceLabelFa = confidenceLabelFa,
    urgency = urgency,
    urgencyLabelFa = urgencyLabelFa,
    claimId = claimId,
    evolutionLabel = evolutionLabel,
    cautionFa = cautionFa,
    attributionFa = attributionFa,
    eventStatusFa = eventStatusFa,
    twoLevelNoteFa = twoLevelNoteFa,
    origin = origin,
    duplicate = duplicate,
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
    // ---- v1.3.0 tier fields (defaults keep older source files readable) ----
    val priorityTier: Int = 0,
    val subCategory: String = "",
    val lifecycleStatus: String = "ACTIVE",
    val offLocked: Boolean = false,
) {
    /** v1.3.0: true only for lifecycle OFF accounts (e.g. @mossad_career, @ilanadayan1). */
    val isInactive: Boolean get() = lifecycleStatus.equals("OFF", ignoreCase = true) || offLocked
    /** v1.3.0: WATCH (کم‌فعالیت) accounts are not OFF but are flagged amber. */
    val isWatch: Boolean get() = !isInactive && lifecycleStatus.equals("WATCH", ignoreCase = true)
}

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
    const val X = "x"

    val all = listOf(X)

    fun label(type: String): String = when (type) {
        X -> "ایکس"
        else -> type
    }

    fun isSupported(type: String): Boolean = type == X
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

/** v1.2.0 editorial helpers (6 CORE families + EXPLORE, 8 narrative angles, coverage honesty). */
object EditorialGroups {
    const val CORE = "CORE"
    const val EXPLORE = "EXPLORE"

    fun shortLabel(group: String): String = when (group.uppercase()) {
        CORE -> "اصلی (CORE)"
        EXPLORE -> "اکتشافی (EXPLORE)"
        else -> group
    }
}

object EditorialStatuses {
    const val ACTIVE = "ACTIVE"
    const val REVIEW = "REVIEW"
    const val ARCHIVE = "ARCHIVE"

    fun label(status: String): String = when (status.uppercase()) {
        ACTIVE -> "منتخب/فعال"
        REVIEW -> "بازبینی سردبیر"
        ARCHIVE -> "آرشیو"
        else -> status
    }
}

object CoverageLabels {
    fun label(code: String): String = when (code.uppercase()) {
        "TEXT_ONLY" -> "فقط متن/کپشن"
        "MEDIA_UNAVAILABLE" -> "رسانه در دسترس نیست"
        "THREAD_PARTIAL" -> "رشته ناقص"
        "INCONCLUSIVE" -> "نتیجه نامعین"
        else -> code
    }
}

/** v1.3.0: Priority Tier 1 (57 official media/official accounts) and Tier 2 (106 journalists/analysts/politicians/bloggers). */
object PriorityTiers {
    const val TIER1 = 1
    const val TIER2 = 2

    fun title(tier: Int): String = when (tier) {
        TIER1 -> "اولویت ۱"
        TIER2 -> "اولویت ۲"
        else -> "اولویت $tier"
    }

    fun subtitle(tier: Int): String = when (tier) {
        TIER1 -> "۵۷ حساب رسمی: تلویزیون و شبکه‌های خبری، روزنامه‌ها و پایگاه‌های خبری، رادیو و پادکست، نهادهای رسمی/نظامی/امنیتی/کنست"
        TIER2 -> "۱۰۶ حساب: خبرنگاران سیاسی و عمومی، نظامی/امنیتی/اطلاعاتی، عربی/ایران/بین‌الملل، تحلیلگران سیاست و سایبر، سیاستمداران و بلاگران عبری‌زبان"
        else -> ""
    }

    /** Short chip label for a sub_category value from sources_x.json. */
    fun subCategoryShortLabel(sub: String): String = when (sub.trim()) {
        "تلویزیون و شبکه‌های خبری" -> "تلویزیون و شبکهٔ خبری"
        "روزنامه‌ها و پایگاه‌های خبری" -> "روزنامه و پایگاه خبری"
        "رادیو و پادکست‌های خبری" -> "رادیو و پادکست"
        "نهادهای رسمی، نظامی، امنیتی و کنست" -> "نهاد رسمی/نظامی/کنست"
        "خبرنگاران و روزنامه‌نگاران سیاسی و عمومی" -> "خبرنگاران سیاسی/عمومی"
        "خبرنگاران و تحلیلگران نظامی، امنیتی و اطلاعاتی" -> "نظامی/امنیتی/اطلاعاتی"
        "خبرنگاران و تحلیلگران عربی، ایران و بین‌الملل" -> "عربی/ایران/بین‌الملل"
        "تحلیلگران و کارشناسان سیاست، امنیت و سایبر" -> "تحلیلگران سیاست/سایبر"
        "سیاستمداران (ائتلاف، دولت و اپوزیسیون)" -> "سیاستمداران"
        "بلاگران و مفسران عبری‌زبان" -> "بلاگران عبری‌زبان"
        else -> sub.trim()
    }

    /** Canonical sub-category order per tier (matches sources_x.json order; extras are appended after). */
    fun subCategoryOrder(tier: Int): List<String> = when (tier) {
        TIER1 -> listOf(
            "تلویزیون و شبکه‌های خبری",
            "روزنامه‌ها و پایگاه‌های خبری",
            "رادیو و پادکست‌های خبری",
            "نهادهای رسمی، نظامی، امنیتی و کنست",
        )
        TIER2 -> listOf(
            "خبرنگاران و روزنامه‌نگاران سیاسی و عمومی",
            "خبرنگاران و تحلیلگران نظامی، امنیتی و اطلاعاتی",
            "خبرنگاران و تحلیلگران عربی، ایران و بین‌الملل",
            "تحلیلگران و کارشناسان سیاست، امنیت و سایبر",
            "سیاستمداران (ائتلاف، دولت و اپوزیسیون)",
            "بلاگران و مفسران عبری‌زبان",
        )
        else -> emptyList()
    }

    fun statusLabel(acc: XAccount): String = when {
        acc.isInactive -> "غیرفعال"
        acc.isWatch -> "کم‌فعالیت"
        else -> "فعال"
    }

    fun splitFocus(focus: String): List<String> = focus
        .split('،', ',', '؛', ';', '|')
        .map { it.trim() }
        .filter { it.isNotEmpty() }
        .take(6)
}

object NarrativeAngles {
    val labels: Map<String, String> = linkedMapOf(
        "contrast" to "تضاد",
        "expose" to "افشا",
        "critique" to "نقد",
        "testimony" to "شهادت",
        "identity" to "هویت",
        "conditional_forecast" to "پیش‌بینی مشروط",
        "mechanism" to "سازوکار",
        "qa" to "پرسش‌وپاسخ",
    )

    fun label(key: String): String = labels[key] ?: key
}
