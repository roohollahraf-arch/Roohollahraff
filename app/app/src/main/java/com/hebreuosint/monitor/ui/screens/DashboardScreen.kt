package com.hebreuosint.monitor.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.Duration
import java.time.Instant
import com.hebreuosint.monitor.data.Categories
import com.hebreuosint.monitor.data.FeedItem
import com.hebreuosint.monitor.data.Priorities
import com.hebreuosint.monitor.data.SourceTypes
import com.hebreuosint.monitor.ui.components.FeedItemCard
import com.hebreuosint.monitor.ui.components.ScreenHeader
import com.hebreuosint.monitor.ui.components.SectionCard
import com.hebreuosint.monitor.ui.components.SelectChip
import com.hebreuosint.monitor.ui.theme.Critical
import com.hebreuosint.monitor.ui.theme.Outline
import com.hebreuosint.monitor.ui.theme.Primary
import com.hebreuosint.monitor.ui.theme.Secondary
import com.hebreuosint.monitor.ui.theme.Success
import com.hebreuosint.monitor.ui.theme.SurfaceVariant
import com.hebreuosint.monitor.ui.theme.TextPrimary
import com.hebreuosint.monitor.ui.theme.TextSecondary
import com.hebreuosint.monitor.ui.theme.priorityColor
import com.hebreuosint.monitor.util.TimeFormat

@Composable
fun DashboardScreen(
    items: List<FeedItem>,
    lastSync: Long,
    lastError: String,
    hasFeedUrl: Boolean,
    syncing: Boolean,
    onRefresh: () -> Unit,
    onQuickFilter: (priority: String?, sourceType: String?, category: String?, editorial: String?) -> Unit,
    onToggleSaved: (FeedItem) -> Unit,
) {
    val fa = TimeFormat

    val criticalCount = remember(items) { items.count { it.priority == Priorities.CRITICAL } }
    val highCount = remember(items) { items.count { it.priority == Priorities.HIGH } }
    val mediumCount = remember(items) { items.count { it.priority == Priorities.MEDIUM } }
    val supplementalCount = remember(items) { items.count { it.priority == Priorities.SUPPLEMENTAL } }
    val xCount = remember(items) { items.count { it.sourceType == SourceTypes.X } }
    val translatedCount = remember(items) { items.count { it.translationSource != "untranslated" } }
    val aiTranslatedCount = remember(items) { items.count { it.translationSource == "gemini" || it.translationSource == "groq" } }
    val last24Count = remember(items) {
        val now = Instant.now()
        items.count { item ->
            val dt = TimeFormat.parseIso(item.publishedAt)
            dt != null && Duration.between(dt.toInstant(), now).toHours() < 24
        }
    }
    val categoryCounts = remember(items) {
        Categories.labels.keys.associateWith { cid -> items.count { it.category == cid } }
    }
    val maxCategory = remember(categoryCounts) { (categoryCounts.values.maxOrNull() ?: 1).coerceAtLeast(1) }
    // ---- v1.2.0 editorial rollups computed locally over the loaded feed ----
    val coreCount = remember(items) { items.count { it.editorialGroup.equals("CORE", ignoreCase = true) } }
    val exploreCount = remember(items) { items.count { it.editorialGroup.equals("EXPLORE", ignoreCase = true) } }
    val editorialTotal = coreCount + exploreCount
    val corePct = if (editorialTotal > 0) (coreCount * 100f / editorialTotal) else 0f
    val explorePct = if (editorialTotal > 0) 100f - corePct else 0f
    val corePctInt = kotlin.math.round(corePct).toInt()
    val explorePctInt = kotlin.math.round(explorePct).toInt()
    val reviewCount = remember(items) { items.count { it.isEditorialReview } }
    val activeCount = remember(items) { items.count { it.isEditorialActive } }
    val coverageCounts = remember(items) {
        items.groupingBy { it.coverage.ifBlank { "" } }.eachCount()
    }
    val highlights = remember(items) {
        (items.filter { it.priority == Priorities.CRITICAL } + items.filter { it.priority == Priorities.HIGH })
            .distinctBy { it.id }
            .take(6)
    }

    LazyColumn(
        modifier = Modifier.fillMaxWidth(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                ScreenHeader(
                    title = "داشبورد رصد عبری",
                    subtitle = "رصد شبانه‌روزی ویدئوهای عبری‌زبان — فقط ایکس",
                    modifier = Modifier.weight(1f),
                )
                IconButton(onClick = onRefresh, enabled = !syncing) {
                    if (syncing) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(20.dp),
                            strokeWidth = 2.dp,
                            color = Primary,
                        )
                    } else {
                        Icon(Icons.Filled.Refresh, contentDescription = "همگام‌سازی", tint = Primary)
                    }
                }
            }
        }

        item {
            SectionCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(9.dp)
                            .clip(CircleShape)
                            .background(if (hasFeedUrl) Success else Secondary)
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(
                        text = if (hasFeedUrl) "آرشیو GitHub متصل است" else "حالت آفلاین — دادهٔ نمونهٔ همراه اپ",
                        color = TextPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
                Spacer(Modifier.height(8.dp))
                Row {
                    Text("آخرین همگام‌سازی (تهران): ", color = TextSecondary, fontSize = 12.sp)
                    Text(
                        text = fa.epochTehranDateTime(lastSync),
                        color = TextPrimary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
                if (lastError.isNotBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = "آخرین خطا: $lastError",
                        color = Critical,
                        fontSize = 11.sp,
                        lineHeight = 17.sp,
                    )
                }
                if (!hasFeedUrl) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = "برای فعال‌شدن پایش زنده، از تب «منابع و تنظیمات» آدرس فید خام GitHub را وارد کنید. جزئیات راه‌اندازی در README پروژه آمده است.",
                        color = TextSecondary,
                        fontSize = 11.sp,
                        lineHeight = 17.sp,
                    )
                }
            }
        }

        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                StatBox(
                    value = fa.toFaDigits(items.size.toString()),
                    label = "کل موارد",
                    accent = Primary,
                    modifier = Modifier.weight(1f),
                )
                StatBox(
                    value = fa.toFaDigits(criticalCount.toString()),
                    label = "🔴 فوری",
                    accent = Critical,
                    modifier = Modifier.weight(1f),
                )
                StatBox(
                    value = fa.toFaDigits(last24Count.toString()),
                    label = "۲۴ ساعت اخیر",
                    accent = Secondary,
                    modifier = Modifier.weight(1f),
                )
            }
        }

        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                StatBox(
                    value = fa.toFaDigits(xCount.toString()),
                    label = "ایکس",
                    accent = Primary,
                    modifier = Modifier.weight(1f),
                )
                StatBox(
                    value = fa.toFaDigits(criticalCount.toString()),
                    label = "🔴 فوری",
                    accent = Critical,
                    modifier = Modifier.weight(1f),
                )
                StatBox(
                    value = fa.toFaDigits(translatedCount.toString()),
                    label = "ترجمهٔ فارسی",
                    accent = Success,
                    modifier = Modifier.weight(1f),
                )
            }
        }

        item {
            SectionCard {
                Text("نسبت ۷۰/۳۰ — اصلی (CORE) در برابر اکتشافی (EXPLORE)", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                    Text("اصلی: ${fa.toFaDigits(coreCount.toString())} (${fa.toFaDigits(corePctInt.toString())}٪)", color = Primary, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    Spacer(Modifier.weight(1f))
                    Text("اکتشافی: ${fa.toFaDigits(exploreCount.toString())} (${fa.toFaDigits(explorePctInt.toString())}٪)", color = Secondary, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
                Spacer(Modifier.height(6.dp))
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(10.dp)
                        .clip(RoundedCornerShape(50))
                        .background(SurfaceVariant)
                ) {
                    if (editorialTotal > 0) {
                        if (coreCount > 0) {
                            Box(
                                modifier = Modifier
                                    .weight(coreCount.toFloat())
                                    .height(10.dp)
                                    .background(Primary)
                            )
                        }
                        if (exploreCount > 0) {
                            Box(
                                modifier = Modifier
                                    .weight(exploreCount.toFloat())
                                    .height(10.dp)
                                    .background(Secondary)
                            )
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    text = "🎯 منتخب/فعال: ${fa.toFaDigits(activeCount.toString())} مورد • 🟡 بازبینی (REVIEW): ${fa.toFaDigits(reviewCount.toString())} مورد",
                    color = TextPrimary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(Modifier.height(4.dp))
                val covText = buildString {
                    val textOnly = coverageCounts["TEXT_ONLY"] ?: 0
                    val mediaUnavailable = coverageCounts["MEDIA_UNAVAILABLE"] ?: 0
                    val threadPartial = coverageCounts["THREAD_PARTIAL"] ?: 0
                    val inconclusive = coverageCounts["INCONCLUSIVE"] ?: 0
                    append("👁 پوشش واقعی: فقط متن/کپشن ${fa.toFaDigits(textOnly.toString())} • رسانه در دسترس نیست ${fa.toFaDigits(mediaUnavailable.toString())} • رشته ناقص ${fa.toFaDigits(threadPartial.toString())} • نتیجه نامعین ${fa.toFaDigits(inconclusive.toString())}")
                }
                Text(text = covText, color = TextSecondary, fontSize = 11.sp, lineHeight = 17.sp)
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "هیچ ادعایی دربارهٔ تماشای ویدیو یا شنیدن صدا نمی‌شود؛ موارد دارای متن فقط کپشن/متن پست خوانده شده‌اند. نسبت ۷۰/۳۰ هدف تحریریه است، نه وزن متن در برابر ویدیو.",
                    color = TextSecondary,
                    fontSize = 10.sp,
                    lineHeight = 15.sp,
                )
            }
        }

        item {
            SectionCard {
                Text("وضعیت ترجمهٔ فارسی", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "${fa.toFaDigits(translatedCount.toString())} مورد از ${fa.toFaDigits(items.size.toString())} مورد به فارسی ترجمه شده است" +
                        if (aiTranslatedCount > 0) " (${fa.toFaDigits(aiTranslatedCount.toString())} مورد با هوش مصنوعی)" else "",
                    color = TextSecondary,
                    fontSize = 12.sp,
                    lineHeight = 18.sp,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "عنوان و خلاصهٔ فارسی در صدر هر کارت است و متن اصلی عبری با «نمایش متن اصلی عبری» قابل مشاهده است. خلاصه‌ها بر اساس عنوان و توضیحات ویدئو هستند (بدون تماشای ویدئو).",
                    color = TextSecondary,
                    fontSize = 11.sp,
                    lineHeight = 17.sp,
                )
            }
        }

        item {
            SectionCard {
                Text("توزیع اولویت‌ها", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    PriorityCount(Priorities.CRITICAL, criticalCount, Modifier.weight(1f))
                    PriorityCount(Priorities.HIGH, highCount, Modifier.weight(1f))
                    PriorityCount(Priorities.MEDIUM, mediumCount, Modifier.weight(1f))
                    PriorityCount(Priorities.SUPPLEMENTAL, supplementalCount, Modifier.weight(1f))
                }
                Spacer(Modifier.height(10.dp))
                Text(
                    text = "منابع: ایکس ${fa.toFaDigits(xCount.toString())} (تنها منبع این برنامه)",
                    color = TextSecondary,
                    fontSize = 11.sp,
                )
            }
        }

        item {
            SectionCard {
                Text("محورهای هفت‌گانه", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(10.dp))
                Categories.labels.forEach { (cid, label) ->
                    val count = categoryCounts[cid] ?: 0
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.padding(vertical = 4.dp)
                    ) {
                        Text(
                            text = label,
                            color = TextSecondary,
                            fontSize = 12.sp,
                            modifier = Modifier.width(176.dp),
                            maxLines = 1,
                        )
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .height(8.dp)
                                .clip(RoundedCornerShape(50))
                                .background(SurfaceVariant)
                        ) {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth((count.toFloat() / maxCategory.toFloat()).coerceIn(0.02f, 1f))
                                    .height(8.dp)
                                    .clip(RoundedCornerShape(50))
                                    .background(Primary)
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        Text(
                            text = fa.toFaDigits(count.toString()),
                            color = TextPrimary,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.width(34.dp),
                        )
                    }
                }
            }
        }

        item {
            Column {
                Text("فیلترهای سریع", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(8.dp))
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    item { SelectChip("🔴 فقط فوری", false, { onQuickFilter(Priorities.CRITICAL, null, null, null) }) }
                    item { SelectChip("✖ ایکس", false, { onQuickFilter(null, SourceTypes.X, null, null) }) }
                    item { SelectChip("🎯 اصلی (CORE)", false, { onQuickFilter(null, null, null, "CORE") }) }
                    item { SelectChip("🧭 اکتشافی (EXPLORE)", false, { onQuickFilter(null, null, null, "EXPLORE") }) }
                    item { SelectChip("🟡 بازبینی (REVIEW)", false, { onQuickFilter(null, null, null, "REVIEW") }) }
                    item { SelectChip("📰 همه موارد", false, { onQuickFilter(null, null, null, null) }) }
                }
            }
        }

        item {
            Text(
                text = "برجسته‌ترین‌ها (فوری و بسیار مهم)",
                color = TextPrimary,
                fontSize = 16.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.padding(top = 4.dp),
            )
        }

        if (highlights.isEmpty()) {
            item {
                SectionCard {
                    Text(
                        text = "هنوز موردی دریافت نشده است. دکمهٔ به‌روزرسانی را بزنید یا آدرس آرشیو GitHub را در تنظیمات وارد کنید.",
                        color = TextSecondary,
                        fontSize = 12.sp,
                        lineHeight = 19.sp,
                    )
                }
            }
        } else {
            items(highlights, key = { "hl_${it.id}" }) { item ->
                FeedItemCard(item = item, onToggleSaved = { onToggleSaved(item) })
            }
        }
    }
}

@Composable
private fun StatBox(
    value: String,
    label: String,
    accent: Color,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .background(SurfaceVariant.copy(alpha = 0.55f))
            .border(1.dp, Outline, RoundedCornerShape(14.dp))
            .padding(vertical = 12.dp, horizontal = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(text = value, color = accent, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(2.dp))
        Text(text = label, color = TextSecondary, fontSize = 11.sp, maxLines = 1)
    }
}

@Composable
private fun PriorityCount(priority: String, count: Int, modifier: Modifier = Modifier) {
    val color = priorityColor(priority)
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(12.dp))
            .background(color.copy(alpha = 0.12f))
            .border(1.dp, color.copy(alpha = 0.4f), RoundedCornerShape(12.dp))
            .padding(vertical = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(text = Priorities.emoji(priority), fontSize = 14.sp)
        Spacer(Modifier.height(2.dp))
        Text(
            text = TimeFormat.toFaDigits(count.toString()),
            color = color,
            fontSize = 16.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(text = Priorities.shortLabel(priority), color = TextSecondary, fontSize = 9.sp, maxLines = 1)
    }
}
