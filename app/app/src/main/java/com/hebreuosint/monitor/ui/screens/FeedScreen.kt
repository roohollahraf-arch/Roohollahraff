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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.hebreuosint.monitor.data.Categories
import com.hebreuosint.monitor.data.EditorialGroups
import com.hebreuosint.monitor.data.EditorialStatuses
import com.hebreuosint.monitor.data.FeedItem
import com.hebreuosint.monitor.data.NarrativeAngles
import com.hebreuosint.monitor.data.Priorities
import com.hebreuosint.monitor.data.SourceTypes
import com.hebreuosint.monitor.ui.components.EmptyState
import com.hebreuosint.monitor.ui.components.FeedItemCard
import com.hebreuosint.monitor.ui.components.ScreenHeader
import com.hebreuosint.monitor.ui.components.SelectChip
import com.hebreuosint.monitor.ui.theme.Outline
import com.hebreuosint.monitor.ui.theme.Primary
import com.hebreuosint.monitor.ui.theme.Surface
import com.hebreuosint.monitor.ui.theme.TextPrimary
import com.hebreuosint.monitor.ui.theme.TextSecondary
import com.hebreuosint.monitor.util.TimeFormat

@Composable
fun FeedScreen(
    items: List<FeedItem>,
    query: String,
    onQueryChange: (String) -> Unit,
    priorityFilter: String,
    onPriorityChange: (String) -> Unit,
    sourceFilter: String,
    onSourceChange: (String) -> Unit,
    categoryFilter: String,
    onCategoryChange: (String) -> Unit,
    editorialFilter: String,
    onEditorialChange: (String) -> Unit,
    angleFilter: String,
    onAngleChange: (String) -> Unit,
    onToggleSaved: (FeedItem) -> Unit,
) {
    val filtered = remember(items, query, priorityFilter, sourceFilter, categoryFilter, editorialFilter, angleFilter) {
        val q = query.trim().lowercase()
        items.filter { item ->
            val matchPriority = priorityFilter == "all" || item.priority == priorityFilter
            val matchSource = sourceFilter == "all" || item.sourceType == sourceFilter
            val matchCategory = categoryFilter == "all" || item.category == categoryFilter
            val matchEditorial = when (editorialFilter) {
                "all" -> true
                "CORE" -> item.editorialGroup.equals(EditorialGroups.CORE, ignoreCase = true)
                "EXPLORE" -> item.editorialGroup.equals(EditorialGroups.EXPLORE, ignoreCase = true)
                "REVIEW" -> item.editorialStatus.equals(EditorialStatuses.REVIEW, ignoreCase = true)
                else -> true
            }
            val matchAngle = angleFilter == "all" || item.narrativeAngle == angleFilter
            val matchQuery = q.isEmpty() ||
                item.titleFa.lowercase().contains(q) ||
                item.summaryFa.lowercase().contains(q) ||
                item.noteFa.lowercase().contains(q) ||
                item.title.lowercase().contains(q) ||
                item.summary.lowercase().contains(q) ||
                item.sourceName.lowercase().contains(q) ||
                item.sourceNameFa.lowercase().contains(q) ||
                item.claimId.lowercase().contains(q) ||
                item.narrativeAngleLabelFa.lowercase().contains(q) ||
                item.coreFamilyLabelFa.lowercase().contains(q) ||
                item.matchedKeywords.any { it.lowercase().contains(q) }
            matchPriority && matchSource && matchCategory && matchEditorial && matchAngle && matchQuery
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Column(modifier = Modifier.padding(horizontal = 16.dp)) {
            ScreenHeader(
                title = "فید اخبار",
                subtitle = "آرشیو زندهٔ ${TimeFormat.toFaDigits(items.size.toString())} مورد از ایکس؛ ترجمهٔ فارسی در صدر هر کارت",
            )
            OutlinedTextField(
                value = query,
                onValueChange = onQueryChange,
                singleLine = true,
                placeholder = { Text("جستجو در عنوان و خلاصهٔ فارسی، متن عبری، منبع یا کلیدواژه…", fontSize = 12.sp) },
                leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null, tint = TextSecondary) },
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(14.dp),
                textStyle = androidx.compose.ui.text.TextStyle(fontSize = 13.sp, color = TextPrimary),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = Primary,
                    unfocusedBorderColor = Outline,
                    cursorColor = Primary,
                    focusedContainerColor = Surface,
                    unfocusedContainerColor = Surface,
                    focusedPlaceholderColor = TextSecondary,
                    unfocusedPlaceholderColor = TextSecondary,
                ),
            )
            Spacer(Modifier.height(8.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item {
                    SelectChip("همه اولویت‌ها", priorityFilter == "all", { onPriorityChange("all") })
                }
                Priorities.all.forEach { p ->
                    item(key = "p_$p") {
                        SelectChip(
                            text = "${Priorities.emoji(p)} ${Priorities.shortLabel(p)}",
                            selected = priorityFilter == p,
                            onClick = { onPriorityChange(p) },
                        )
                    }
                }
            }
            Spacer(Modifier.height(6.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item {
                    SelectChip("همه منابع", sourceFilter == "all", { onSourceChange("all") })
                }
                SourceTypes.all.forEach { s ->
                    val label = SourceTypes.label(s)
                    item(key = "s_$s") {
                        SelectChip(label, sourceFilter == s, { onSourceChange(s) })
                    }
                }
            }
            Spacer(Modifier.height(6.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item {
                    SelectChip("همه محورها", categoryFilter == "all", { onCategoryChange("all") })
                }
                Categories.labels.forEach { (cid, _) ->
                    item(key = "c_$cid") {
                        SelectChip(
                            text = Categories.shortLabel(cid),
                            selected = categoryFilter == cid,
                            onClick = { onCategoryChange(cid) },
                        )
                    }
                }
            }
            Spacer(Modifier.height(6.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item { SelectChip("همه (گروه تحریریه)", editorialFilter == "all", { onEditorialChange("all") }) }
                item { SelectChip("اصلی (CORE)", editorialFilter == "CORE", { onEditorialChange("CORE") }) }
                item { SelectChip("اکتشافی (EXPLORE)", editorialFilter == "EXPLORE", { onEditorialChange("EXPLORE") }) }
                item { SelectChip("بازبینی (REVIEW)", editorialFilter == "REVIEW", { onEditorialChange("REVIEW") }) }
            }
            Spacer(Modifier.height(6.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item { SelectChip("همهٔ زاویه‌ها", angleFilter == "all", { onAngleChange("all") }) }
                NarrativeAngles.labels.forEach { (key, label) ->
                    item(key = "a_$key") {
                        SelectChip(text = "🧭 $label", selected = angleFilter == key, onClick = { onAngleChange(key) })
                    }
                }
            }
            Spacer(Modifier.height(8.dp))
            Text(
                text = "${TimeFormat.toFaDigits(filtered.size.toString())} مورد مطابق فیلتر",
                color = TextSecondary,
                fontSize = 11.sp,
                fontWeight = FontWeight.Medium,
            )
            Spacer(Modifier.height(4.dp))
        }

        if (filtered.isEmpty()) {
            EmptyState(
                icon = "🔍",
                title = "موردی با این فیلترها پیدا نشد",
                hint = "فیلترها را پاک کنید یا در تب «منابع و تنظیمات» آدرس آرشیو GitHub را وارد و همگام‌سازی کنید.",
            )
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(filtered, key = { it.id }) { item ->
                    FeedItemCard(item = item, onToggleSaved = { onToggleSaved(item) })
                }
            }
        }
    }
}
