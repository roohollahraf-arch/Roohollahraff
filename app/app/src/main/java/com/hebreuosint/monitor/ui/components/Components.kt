package com.hebreuosint.monitor.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.FavoriteBorder
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import coil.request.ImageRequest
import com.hebreuosint.monitor.data.Categories
import com.hebreuosint.monitor.data.FeedItem
import com.hebreuosint.monitor.data.Priorities
import com.hebreuosint.monitor.data.SourceTypes
import com.hebreuosint.monitor.data.TranslationSources
import com.hebreuosint.monitor.ui.theme.Outline
import com.hebreuosint.monitor.ui.theme.Primary
import com.hebreuosint.monitor.ui.theme.Secondary
import com.hebreuosint.monitor.ui.theme.Surface
import com.hebreuosint.monitor.ui.theme.SurfaceVariant
import com.hebreuosint.monitor.ui.theme.TextPrimary
import com.hebreuosint.monitor.ui.theme.TextSecondary
import com.hebreuosint.monitor.ui.theme.priorityColor
import com.hebreuosint.monitor.ui.theme.sourceTypeColor
import com.hebreuosint.monitor.util.Intents
import com.hebreuosint.monitor.util.TimeFormat

@Composable
fun PriorityBadge(priority: String, modifier: Modifier = Modifier) {
    val color = priorityColor(priority)
    Row(
        modifier = modifier
            .clip(RoundedCornerShape(50))
            .background(color.copy(alpha = 0.16f))
            .border(1.dp, color.copy(alpha = 0.55f), RoundedCornerShape(50))
            .padding(horizontal = 8.dp, vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(text = Priorities.emoji(priority), fontSize = 10.sp)
        Spacer(Modifier.width(4.dp))
        Text(
            text = Priorities.shortLabel(priority),
            color = color,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold,
        )
    }
}

@Composable
fun SourceBadge(sourceType: String, modifier: Modifier = Modifier) {
    val color = sourceTypeColor(sourceType)
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(6.dp))
            .background(color.copy(alpha = 0.14f))
            .padding(horizontal = 6.dp, vertical = 2.dp)
    ) {
        Text(
            text = SourceTypes.label(sourceType),
            color = color,
            fontSize = 10.sp,
            fontWeight = FontWeight.Bold,
        )
    }
}

@Composable
fun CategoryBadge(category: String, modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(6.dp))
            .background(Primary.copy(alpha = 0.13f))
            .padding(horizontal = 8.dp, vertical = 3.dp)
    ) {
        Text(
            text = Categories.shortLabel(category),
            color = Primary,
            fontSize = 11.sp,
            fontWeight = FontWeight.Medium,
        )
    }
}

@Composable
fun SelectChip(
    text: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val bg = if (selected) Primary.copy(alpha = 0.24f) else SurfaceVariant
    val border = if (selected) Primary else Outline
    val textColor = if (selected) TextPrimary else TextSecondary
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(50))
            .background(bg)
            .border(1.dp, border, RoundedCornerShape(50))
            .clickable { onClick() }
            .padding(horizontal = 12.dp, vertical = 6.dp)
    ) {
        Text(
            text = text,
            color = textColor,
            fontSize = 12.sp,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
        )
    }
}

@Composable
fun ScreenHeader(
    title: String,
    subtitle: String? = null,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier.fillMaxWidth().padding(top = 14.dp, bottom = 6.dp)) {
        Text(text = title, color = TextPrimary, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        if (!subtitle.isNullOrBlank()) {
            Spacer(Modifier.height(2.dp))
            Text(text = subtitle, color = TextSecondary, fontSize = 12.sp, lineHeight = 18.sp)
        }
    }
}

@Composable
fun SectionCard(
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit,
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(Surface)
            .border(1.dp, Outline, RoundedCornerShape(16.dp))
            .padding(14.dp)
    ) {
        content()
    }
}

@Composable
fun EmptyState(icon: String, title: String, hint: String? = null) {
    Column(
        modifier = Modifier.fillMaxWidth().padding(vertical = 44.dp, horizontal = 20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(text = icon, fontSize = 34.sp)
        Spacer(Modifier.height(8.dp))
        Text(text = title, color = TextPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
        if (!hint.isNullOrBlank()) {
            Spacer(Modifier.height(4.dp))
            Text(text = hint, color = TextSecondary, fontSize = 12.sp, textAlign = TextAlign.Center, lineHeight = 19.sp)
        }
    }
}

/**
 * Expandable original-Hebrew block so the reader can always verify the translation
 * against the original text.
 */
@Composable
fun HebrewOriginalToggle(item: FeedItem, modifier: Modifier = Modifier) {
    var expanded by remember(item.id) { mutableStateOf(false) }
    Column(modifier = modifier.fillMaxWidth()) {
        Text(
            text = if (expanded) "▴ پنهان‌کردن متن اصلی عبری" else "▾ نمایش متن اصلی عبری (برای راستی‌آزمایی)",
            color = Secondary,
            fontSize = 11.sp,
            fontWeight = FontWeight.Medium,
            modifier = Modifier
                .clip(RoundedCornerShape(8.dp))
                .clickable { expanded = !expanded }
                .padding(vertical = 4.dp, horizontal = 2.dp),
        )
        if (expanded) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(SurfaceVariant)
                    .border(1.dp, Outline, RoundedCornerShape(10.dp))
                    .padding(10.dp)
            ) {
                Text(
                    text = item.title,
                    color = TextPrimary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    lineHeight = 20.sp,
                )
                if (item.summary.isNotBlank() && item.summary != item.title) {
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = item.summary,
                        color = TextSecondary,
                        fontSize = 12.sp,
                        lineHeight = 18.sp,
                    )
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "منبع ترجمه: ${TranslationSources.label(item.translationSource)}" +
                        if (item.reviewStatusFa.isNotBlank()) " • وضعیت بررسی: ${item.reviewStatusFa}" else "",
                    color = TextSecondary,
                    fontSize = 10.sp,
                    lineHeight = 15.sp,
                )
            }
        }
    }
}

/** Primary feed card: Persian headline + Persian summary, badges, note, claim status, actions. */
@Composable
fun FeedItemCard(
    item: FeedItem,
    onToggleSaved: () -> Unit,
    modifier: Modifier = Modifier,
    onOpen: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    val openAction: () -> Unit = onOpen ?: { Intents.openUrl(context, item.url) }
    val borderColor = priorityColor(item.priority).copy(alpha = 0.35f)

    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(Surface)
            .border(1.dp, borderColor, RoundedCornerShape(16.dp))
            .clickable { openAction() }
            .padding(12.dp)
    ) {
        if (!item.thumbnailUrl.isNullOrBlank()) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(172.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(SurfaceVariant)
            ) {
                AsyncImage(
                    model = ImageRequest.Builder(context)
                        .data(item.thumbnailUrl)
                        .crossfade(true)
                        .build(),
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
                Row(modifier = Modifier.align(Alignment.TopStart).padding(8.dp)) {
                    PriorityBadge(item.priority)
                }
                if (item.isVideo) {
                    Box(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .padding(8.dp)
                            .clip(RoundedCornerShape(6.dp))
                            .background(Color.Black.copy(alpha = 0.7f))
                            .padding(horizontal = 6.dp, vertical = 2.dp)
                    ) {
                        Text(
                            text = item.videoDuration ?: "▶ ویدیو",
                            color = Color.White,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                }
            }
            Spacer(Modifier.height(10.dp))
        }

        Row(verticalAlignment = Alignment.CenterVertically) {
            if (item.thumbnailUrl.isNullOrBlank()) {
                PriorityBadge(item.priority)
                Spacer(Modifier.width(6.dp))
            }
            SourceBadge(item.sourceType)
            Spacer(Modifier.width(6.dp))
            Text(
                text = item.displaySource,
                color = TextSecondary,
                fontSize = 11.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = TimeFormat.relative(item.publishedAt),
                color = TextSecondary,
                fontSize = 11.sp,
            )
        }

        Spacer(Modifier.height(3.dp))
        Text(
            text = "🕒 ${TimeFormat.tehranDateTime(item.displayTehran)} تهران" +
                if (item.publishedAtJalaliFa.isNotBlank()) " • ${item.publishedAtJalaliFa}" else "",
            color = TextSecondary,
            fontSize = 10.sp,
            lineHeight = 15.sp,
        )

        Spacer(Modifier.height(6.dp))
        // Persian (translated) headline — shown prominently
        Text(
            text = item.displayTitle,
            color = TextPrimary,
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold,
            lineHeight = 23.sp,
            maxLines = 4,
            overflow = TextOverflow.Ellipsis,
        )

        if (item.displaySummary.isNotBlank() && item.displaySummary != item.displayTitle) {
            Spacer(Modifier.height(4.dp))
            Text(
                text = item.displaySummary,
                color = TextSecondary,
                fontSize = 12.sp,
                lineHeight = 19.sp,
                maxLines = 4,
                overflow = TextOverflow.Ellipsis,
            )
        }

        if (item.noteFa.isNotBlank()) {
            Spacer(Modifier.height(6.dp))
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(Primary.copy(alpha = 0.08f))
                    .padding(horizontal = 8.dp, vertical = 5.dp)
            ) {
                Text(
                    text = "🔍 نکته مهم: ${item.noteFa}",
                    color = TextSecondary,
                    fontSize = 11.sp,
                    lineHeight = 17.sp,
                )
            }
        }

        if (item.claimStatusFa.isNotBlank()) {
            Spacer(Modifier.height(5.dp))
            Text(
                text = "📊 وضعیت ادعا: ${item.claimStatusFa}",
                color = TextSecondary,
                fontSize = 10.sp,
                lineHeight = 15.sp,
            )
        }

        Spacer(Modifier.height(6.dp))
        HebrewOriginalToggle(item)

        Spacer(Modifier.height(4.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            CategoryBadge(item.category)
            Spacer(Modifier.weight(1f))
            IconButton(
                onClick = { Intents.share(context, item.displayTitle, item.url) },
                modifier = Modifier.size(34.dp),
            ) {
                Icon(
                    imageVector = Icons.Filled.Share,
                    contentDescription = "اشتراک‌گذاری",
                    tint = TextSecondary,
                    modifier = Modifier.size(18.dp),
                )
            }
            IconButton(
                onClick = onToggleSaved,
                modifier = Modifier.size(34.dp),
            ) {
                Icon(
                    imageVector = if (item.saved) Icons.Filled.Favorite else Icons.Filled.FavoriteBorder,
                    contentDescription = if (item.saved) "حذف از نشان‌شده‌ها" else "نشان‌کردن",
                    tint = if (item.saved) Secondary else TextSecondary,
                    modifier = Modifier.size(20.dp),
                )
            }
        }
    }
}

/** Dedicated video card with large thumbnail and one-tap play (YouTube or X). */
@Composable
fun VideoCard(
    item: FeedItem,
    onToggleSaved: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val isYouTube = item.sourceType == SourceTypes.YOUTUBE
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(Surface)
            .border(1.dp, priorityColor(item.priority).copy(alpha = 0.35f), RoundedCornerShape(16.dp))
            .clickable { Intents.openUrl(context, item.url) }
            .padding(10.dp)
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(190.dp)
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceVariant)
        ) {
            if (!item.thumbnailUrl.isNullOrBlank()) {
                AsyncImage(
                    model = ImageRequest.Builder(context)
                        .data(item.thumbnailUrl)
                        .crossfade(true)
                        .build(),
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            }
            Box(
                modifier = Modifier
                    .align(Alignment.Center)
                    .size(52.dp)
                    .clip(RoundedCornerShape(50))
                    .background(Color.Black.copy(alpha = 0.6f)),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.Filled.PlayArrow,
                    contentDescription = "پخش",
                    tint = Color.White,
                    modifier = Modifier.size(34.dp),
                )
            }
            Row(modifier = Modifier.align(Alignment.TopStart).padding(8.dp)) {
                PriorityBadge(item.priority)
            }
            if (!item.videoDuration.isNullOrBlank()) {
                Box(
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .padding(8.dp)
                        .clip(RoundedCornerShape(6.dp))
                        .background(Color.Black.copy(alpha = 0.75f))
                        .padding(horizontal = 6.dp, vertical = 2.dp)
                ) {
                    Text(text = item.videoDuration, color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(
            text = item.displayTitle,
            color = TextPrimary,
            fontSize = 14.sp,
            fontWeight = FontWeight.Bold,
            lineHeight = 21.sp,
            maxLines = 3,
            overflow = TextOverflow.Ellipsis,
        )
        if (item.displaySummary.isNotBlank() && item.displaySummary != item.displayTitle) {
            Spacer(Modifier.height(4.dp))
            Text(
                text = item.displaySummary,
                color = TextSecondary,
                fontSize = 12.sp,
                lineHeight = 18.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.height(6.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            SourceBadge(item.sourceType)
            Spacer(Modifier.width(6.dp))
            Text(
                text = item.displaySource,
                color = TextSecondary,
                fontSize = 11.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            Text(text = TimeFormat.relative(item.publishedAt), color = TextSecondary, fontSize = 11.sp)
            IconButton(onClick = onToggleSaved, modifier = Modifier.size(34.dp)) {
                Icon(
                    imageVector = if (item.saved) Icons.Filled.Favorite else Icons.Filled.FavoriteBorder,
                    contentDescription = "نشان‌کردن",
                    tint = if (item.saved) Secondary else TextSecondary,
                    modifier = Modifier.size(20.dp),
                )
            }
        }
        Spacer(Modifier.height(2.dp))
        HebrewOriginalToggle(item)
        Spacer(Modifier.height(4.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            CategoryBadge(item.category)
            Spacer(Modifier.weight(1f))
            Row(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(if (isYouTube) Primary.copy(alpha = 0.18f) else Secondary.copy(alpha = 0.16f))
                    .clickable { Intents.openUrl(context, item.url) }
                    .padding(horizontal = 12.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
            ) {
                Icon(Icons.Filled.PlayArrow, contentDescription = null, tint = if (isYouTube) Primary else Secondary, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text(
                    text = if (isYouTube) "پخش در یوتیوب" else "مشاهده در ایکس",
                    color = if (isYouTube) Primary else Secondary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
        }
    }
}
