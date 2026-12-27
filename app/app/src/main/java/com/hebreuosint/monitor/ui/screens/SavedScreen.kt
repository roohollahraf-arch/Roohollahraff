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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.hebreuosint.monitor.data.FeedItem
import com.hebreuosint.monitor.ui.components.EmptyState
import com.hebreuosint.monitor.ui.components.FeedItemCard
import com.hebreuosint.monitor.ui.components.ScreenHeader
import com.hebreuosint.monitor.ui.theme.Outline
import com.hebreuosint.monitor.ui.theme.Primary
import com.hebreuosint.monitor.ui.theme.Surface
import com.hebreuosint.monitor.ui.theme.TextPrimary
import com.hebreuosint.monitor.ui.theme.TextSecondary
import com.hebreuosint.monitor.util.TimeFormat

@Composable
fun SavedScreen(
    items: List<FeedItem>,
    onToggleSaved: (FeedItem) -> Unit,
) {
    var query by rememberSaveable { mutableStateOf("") }

    val saved = remember(items) { items.filter { it.saved }.sortedByDescending { it.savedAt } }
    val filtered = remember(saved, query) {
        val q = query.trim().lowercase()
        if (q.isEmpty()) saved else saved.filter {
            it.titleFa.lowercase().contains(q) ||
                it.summaryFa.lowercase().contains(q) ||
                it.title.lowercase().contains(q) ||
                it.summary.lowercase().contains(q) ||
                it.sourceName.lowercase().contains(q) ||
                it.sourceNameFa.lowercase().contains(q)
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Column(modifier = Modifier.padding(horizontal = 16.dp)) {
            ScreenHeader(
                title = "نشان‌شده‌ها",
                subtitle = "ذخیره‌شده در حافظهٔ دستگاه — بدون اینترنت هم قابل مطالعه است (عنوان و خلاصهٔ فارسی)",
            )
            Spacer(Modifier.height(4.dp))
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                singleLine = true,
                placeholder = { Text("جستجو در نشان‌شده‌ها…", fontSize = 13.sp) },
                leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null, tint = TextSecondary) },
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(14.dp),
                textStyle = TextStyle(fontSize = 13.sp, color = TextPrimary),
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
            Text(
                text = "${TimeFormat.toFaDigits(filtered.size.toString())} مورد ذخیره‌شده",
                color = TextSecondary,
                fontSize = 11.sp,
            )
            Spacer(Modifier.height(4.dp))
        }

        if (filtered.isEmpty()) {
            EmptyState(
                icon = "🔖",
                title = "هنوز چیزی نشان نکرده‌اید",
                hint = "روی آیکون نشانک در هر خبر یا ویدیو بزنید تا برای مطالعهٔ آفلاین اینجا ذخیره شود.",
            )
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(filtered, key = { "saved_${it.id}" }) { item ->
                    FeedItemCard(item = item, onToggleSaved = { onToggleSaved(item) })
                }
            }
        }
    }
}
