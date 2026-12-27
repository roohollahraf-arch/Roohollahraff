package com.hebreuosint.monitor.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.hebreuosint.monitor.data.FeedItem
import com.hebreuosint.monitor.data.Priorities
import com.hebreuosint.monitor.data.SourceTypes
import com.hebreuosint.monitor.ui.components.EmptyState
import com.hebreuosint.monitor.ui.components.ScreenHeader
import com.hebreuosint.monitor.ui.components.SelectChip
import com.hebreuosint.monitor.ui.components.VideoCard
import com.hebreuosint.monitor.ui.theme.TextSecondary
import com.hebreuosint.monitor.util.TimeFormat

@Composable
fun VideosScreen(
    items: List<FeedItem>,
    onToggleSaved: (FeedItem) -> Unit,
) {
    var filter by rememberSaveable { mutableStateOf("all") }

    val videos = remember(items) { items.filter { it.isVideo || it.sourceType == SourceTypes.YOUTUBE } }
    val filtered = remember(videos, filter) {
        when (filter) {
            "critical" -> videos.filter { it.priority == Priorities.CRITICAL }
            "youtube" -> videos.filter { it.sourceType == SourceTypes.YOUTUBE }
            "x" -> videos.filter { it.sourceType == SourceTypes.X }
            "high" -> videos.filter { it.priority == Priorities.HIGH }
            else -> videos
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Column(modifier = Modifier.padding(horizontal = 16.dp)) {
            ScreenHeader(
                title = "ویدیوها",
                subtitle = "ویدیوهای عبری‌زبان یوتیوب و ایکس با عنوان و خلاصهٔ فارسی؛ برای پخش یک لمس بزنید",
            )
            Spacer(Modifier.height(4.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item { SelectChip("همه ویدیوها", filter == "all", { filter = "all" }) }
                item { SelectChip("🔴 فوری", filter == "critical", { filter = "critical" }) }
                item { SelectChip("🟠 بسیار مهم", filter == "high", { filter = "high" }) }
                item { SelectChip("یوتیوب", filter == "youtube", { filter = "youtube" }) }
                item { SelectChip("ایکس", filter == "x", { filter = "x" }) }
            }
            Spacer(Modifier.height(8.dp))
            Text(
                text = "${TimeFormat.toFaDigits(filtered.size.toString())} ویدیو (از ${TimeFormat.toFaDigits(videos.size.toString())} ویدیوی موجود)",
                color = TextSecondary,
                fontSize = 11.sp,
            )
            Spacer(Modifier.height(4.dp))
        }

        if (filtered.isEmpty()) {
            EmptyState(
                icon = "🎬",
                title = "ویدیویی با این فیلتر نیست",
                hint = "فیلتر را عوض کنید یا فید را به‌روزرسانی کنید.",
            )
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(filtered, key = { "vid_${it.id}" }) { item ->
                    VideoCard(item = item, onToggleSaved = { onToggleSaved(item) })
                }
            }
        }
    }
}
