package com.hebreuosint.monitor.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.hebreuosint.monitor.data.Categories
import com.hebreuosint.monitor.data.XAccount
import com.hebreuosint.monitor.data.YouTubeChannel
import com.hebreuosint.monitor.ui.components.ScreenHeader
import com.hebreuosint.monitor.ui.components.SectionCard
import com.hebreuosint.monitor.ui.components.SelectChip
import com.hebreuosint.monitor.ui.theme.Critical
import com.hebreuosint.monitor.ui.theme.Outline
import com.hebreuosint.monitor.ui.theme.Primary
import com.hebreuosint.monitor.ui.theme.Secondary
import com.hebreuosint.monitor.ui.theme.Success
import com.hebreuosint.monitor.ui.theme.Surface
import com.hebreuosint.monitor.ui.theme.SurfaceVariant
import com.hebreuosint.monitor.ui.theme.TextPrimary
import com.hebreuosint.monitor.ui.theme.TextSecondary
import com.hebreuosint.monitor.util.Intents
import com.hebreuosint.monitor.util.TimeFormat

@Composable
fun SourcesScreen(
    accounts: List<XAccount>,
    youtubeChannels: List<YouTubeChannel>,
    feedUrl: String,
    onSaveFeedUrl: (String) -> Unit,
    autoSync: Boolean,
    onAutoSyncChange: (Boolean) -> Unit,
    intervalMinutes: Int,
    onIntervalChange: (Int) -> Unit,
    notifyCritical: Boolean,
    onNotifyChange: (Boolean) -> Unit,
    lastSync: Long,
    lastError: String,
    syncing: Boolean,
    onRefresh: () -> Unit,
    onLoadBundled: () -> Unit,
) {
    var section by rememberSaveable { mutableStateOf(0) } // 0 = youtube, 1 = x accounts, 2 = settings

    Column(modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        ScreenHeader(
            title = "منابع و تنظیمات",
            subtitle = "بانک ${TimeFormat.toFaDigits(youtubeChannels.size.toString())} کانال یوتیوب + ${TimeFormat.toFaDigits(accounts.size.toString())} حساب واقعی ایکس — فقط همین دو منبع",
        )
        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            item { SelectChip("کانال‌های یوتیوب (${TimeFormat.toFaDigits(youtubeChannels.size.toString())})", section == 0, { section = 0 }) }
            item { SelectChip("حساب‌های ایکس (${TimeFormat.toFaDigits(accounts.size.toString())})", section == 1, { section = 1 }) }
            item { SelectChip("تنظیمات و آرشیو", section == 2, { section = 2 }) }
        }
        Spacer(Modifier.height(8.dp))
        when (section) {
            0 -> YouTubeSection(channels = youtubeChannels, modifier = Modifier.weight(1f))
            1 -> XAccountsSection(accounts = accounts, modifier = Modifier.weight(1f))
            else -> SettingsSection(
                feedUrl = feedUrl,
                onSaveFeedUrl = onSaveFeedUrl,
                autoSync = autoSync,
                onAutoSyncChange = onAutoSyncChange,
                intervalMinutes = intervalMinutes,
                onIntervalChange = onIntervalChange,
                notifyCritical = notifyCritical,
                onNotifyChange = onNotifyChange,
                lastSync = lastSync,
                lastError = lastError,
                syncing = syncing,
                onRefresh = onRefresh,
                onLoadBundled = onLoadBundled,
                modifier = Modifier.weight(1f),
            )
        }
    }
}

@Composable
private fun YouTubeSection(channels: List<YouTubeChannel>, modifier: Modifier = Modifier) {
    var query by rememberSaveable { mutableStateOf("") }
    var category by rememberSaveable { mutableStateOf("all") }

    val filtered = remember(channels, query, category) {
        val q = query.trim().lowercase()
        channels.filter { ch ->
            val matchCat = category == "all" || ch.category == category
            val matchQuery = q.isEmpty() ||
                ch.name.lowercase().contains(q) ||
                ch.nameFa.lowercase().contains(q) ||
                ch.handle.lowercase().contains(q) ||
                ch.focusFa.lowercase().contains(q)
            matchCat && matchQuery
        }
    }

    Column(modifier = modifier) {
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            singleLine = true,
            placeholder = { Text("جستجو در نام کانال، شناسه یا حوزهٔ پوشش…", fontSize = 13.sp) },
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
        Spacer(Modifier.height(6.dp))
        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            item { SelectChip("همه محورها", category == "all", { category = "all" }) }
            Categories.labels.forEach { (cid, _) ->
                item(key = "yt_cat_$cid") {
                    SelectChip(Categories.shortLabel(cid), category == cid, { category = cid })
                }
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(
            text = "${TimeFormat.toFaDigits(filtered.size.toString())} کانال از ${TimeFormat.toFaDigits(channels.size.toString())} کانال تأییدشدهٔ عبری‌زبان یوتیوب (RSS رسمی، تست‌شده)",
            color = TextSecondary,
            fontSize = 11.sp,
        )
        Spacer(Modifier.height(4.dp))
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(filtered, key = { "yt_${it.channelId}" }) { ch ->
                YouTubeChannelCard(ch)
            }
        }
    }
}

@Composable
private fun YouTubeChannelCard(ch: YouTubeChannel) {
    val context = LocalContext.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(Surface)
            .border(1.dp, Outline, RoundedCornerShape(14.dp))
            .padding(12.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(text = ch.nameFa.ifBlank { ch.name }, color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                Text(text = ch.name, color = TextSecondary, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Box {
                Text(
                    text = Categories.shortLabel(ch.category),
                    color = Primary,
                    fontSize = 10.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .background(Primary.copy(alpha = 0.14f))
                        .padding(horizontal = 8.dp, vertical = 3.dp),
                )
            }
        }
        if (ch.focusFa.isNotBlank()) {
            Spacer(Modifier.height(5.dp))
            Text(text = "حوزهٔ پوشش: ${ch.focusFa}", color = TextPrimary, fontSize = 12.sp, lineHeight = 18.sp)
        }
        Spacer(Modifier.height(4.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (ch.handle.isNotBlank()) Pill(text = ch.handle)
            if (ch.channelId.isNotBlank()) Pill(text = ch.channelId)
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(Primary.copy(alpha = 0.18f))
                    .clickable { Intents.openUrl(context, ch.url) }
                    .padding(horizontal = 12.dp, vertical = 6.dp)
            ) {
                Text(text = "باز کردن کانال در یوتیوب", color = Primary, fontSize = 12.sp, fontWeight = FontWeight.Bold)
            }
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceVariant)
                    .clickable { Intents.openUrl(context, ch.url.trimEnd('/') + "/videos") }
                    .padding(horizontal = 12.dp, vertical = 6.dp)
            ) {
                Text(text = "همهٔ ویدیوهای کانال", color = TextPrimary, fontSize = 12.sp)
            }
        }
    }
}

@Composable
private fun XAccountsSection(accounts: List<XAccount>, modifier: Modifier = Modifier) {
    var query by rememberSaveable { mutableStateOf("") }
    var category by rememberSaveable { mutableStateOf("all") }

    val filtered = remember(accounts, query, category) {
        val q = query.trim().lowercase().removePrefix("@")
        accounts.filter { acc ->
            val matchCat = category == "all" || acc.category == category
            val matchQuery = q.isEmpty() ||
                acc.handle.lowercase().contains(q) ||
                acc.focus.lowercase().contains(q) ||
                acc.sourceType.lowercase().contains(q) ||
                acc.affiliation.lowercase().contains(q) ||
                acc.videoHistory.lowercase().contains(q)
            matchCat && matchQuery
        }
    }

    Column(modifier = modifier) {
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            singleLine = true,
            placeholder = { Text("جستجو در حساب‌ها، حوزه تخصصی، وابستگی…", fontSize = 13.sp) },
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
        Spacer(Modifier.height(6.dp))
        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            item { SelectChip("همه محورها", category == "all", { category = "all" }) }
            Categories.labels.forEach { (cid, _) ->
                item(key = "acc_cat_$cid") {
                    SelectChip(Categories.shortLabel(cid), category == cid, { category = cid })
                }
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(
            text = "${TimeFormat.toFaDigits(filtered.size.toString())} حساب از ${TimeFormat.toFaDigits(accounts.size.toString())} حساب واقعی (فقط حساب‌های دیده‌شده در جست‌وجو)",
            color = TextSecondary,
            fontSize = 11.sp,
        )
        Spacer(Modifier.height(4.dp))
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(filtered, key = { "acc_${it.handle}" }) { acc ->
                XAccountCard(acc)
            }
        }
    }
}

@Composable
private fun XAccountCard(acc: XAccount) {
    val context = LocalContext.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(Surface)
            .border(1.dp, Outline, RoundedCornerShape(14.dp))
            .padding(12.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(text = acc.affiliation.ifBlank { acc.name }, color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(text = acc.handle, color = TextSecondary, fontSize = 11.sp)
            }
            Box {
                Text(
                    text = Categories.shortLabel(acc.category),
                    color = Primary,
                    fontSize = 10.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .background(Primary.copy(alpha = 0.14f))
                        .padding(horizontal = 8.dp, vertical = 3.dp),
                )
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(text = acc.focus, color = TextPrimary, fontSize = 12.sp, lineHeight = 18.sp)
        Spacer(Modifier.height(4.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Pill(text = acc.sourceType.ifBlank { "حساب" })
            Pill(text = "ارتباط: ${acc.relevance.ifBlank { "—" }}")
            Pill(text = "بررسی: ${acc.lastChecked.ifBlank { "—" }}")
        }
        if (acc.videoHistory.isNotBlank()) {
            Spacer(Modifier.height(3.dp))
            Text(
                text = "سابقه ویدیو: ${acc.videoHistory}",
                color = TextSecondary,
                fontSize = 11.sp,
                lineHeight = 16.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(Primary.copy(alpha = 0.18f))
                    .clickable { Intents.openUrl(context, acc.url) }
                    .padding(horizontal = 12.dp, vertical = 6.dp)
            ) {
                Text(text = "باز کردن در اپ X", color = Primary, fontSize = 12.sp, fontWeight = FontWeight.Bold)
            }
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceVariant)
                    .clickable { Intents.openUrl(context, acc.searchUrlX) }
                    .padding(horizontal = 12.dp, vertical = 6.dp)
            ) {
                Text(text = "جستجوی ویدیوهای حساب", color = TextPrimary, fontSize = 12.sp)
            }
        }
    }
}

@Composable
private fun Pill(text: String) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(SurfaceVariant)
            .padding(horizontal = 6.dp, vertical = 2.dp)
    ) {
        Text(text = text, color = TextSecondary, fontSize = 10.sp, maxLines = 1)
    }
}

@Composable
private fun SettingsSection(
    feedUrl: String,
    onSaveFeedUrl: (String) -> Unit,
    autoSync: Boolean,
    onAutoSyncChange: (Boolean) -> Unit,
    intervalMinutes: Int,
    onIntervalChange: (Int) -> Unit,
    notifyCritical: Boolean,
    onNotifyChange: (Boolean) -> Unit,
    lastSync: Long,
    lastError: String,
    syncing: Boolean,
    onRefresh: () -> Unit,
    onLoadBundled: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var draft by rememberSaveable(feedUrl) { mutableStateOf(feedUrl) }

    Column(
        modifier = modifier.verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        SectionCard {
            Text("آرشیو GitHub (feed.json)", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Text(
                text = "آدرس فید خام (Raw) یا کوتاه‌شده مثل USER/REPO را وارد کنید؛ اپ خودش لینک raw گیت‌هاب را می‌سازد.",
                color = TextSecondary,
                fontSize = 11.sp,
                lineHeight = 17.sp,
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = draft,
                onValueChange = { draft = it },
                placeholder = { Text("https://raw.githubusercontent.com/USER/REPO/main/data/feed.json", fontSize = 11.sp) },
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp),
                textStyle = TextStyle(fontSize = 12.sp, color = TextPrimary),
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
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { onSaveFeedUrl(draft) },
                    colors = ButtonDefaults.buttonColors(containerColor = Primary, contentColor = Color.White),
                    shape = RoundedCornerShape(10.dp),
                ) {
                    Text("ذخیره و همگام‌سازی", fontSize = 12.sp)
                }
                OutlinedButton(
                    onClick = onLoadBundled,
                    shape = RoundedCornerShape(10.dp),
                ) {
                    Text("دادهٔ نمونهٔ همراه اپ", fontSize = 12.sp)
                }
            }
        }

        SectionCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("همگام‌سازی خودکار پس‌زمینه", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                    Text(
                        text = "با WorkManager فید GitHub را در پس‌زمینه دریافت می‌کند (حداقل ۱۵ دقیقه).",
                        color = TextSecondary,
                        fontSize = 11.sp,
                        lineHeight = 16.sp,
                    )
                }
                Spacer(Modifier.width(8.dp))
                Switch(checked = autoSync, onCheckedChange = onAutoSyncChange)
            }
            Spacer(Modifier.height(8.dp))
            Text("فاصلهٔ همگام‌سازی", color = TextSecondary, fontSize = 11.sp)
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(15, 30, 60).forEach { m ->
                    SelectChip(
                        text = "${TimeFormat.toFaDigits(m.toString())} دقیقه",
                        selected = intervalMinutes == m,
                        onClick = { onIntervalChange(m) },
                    )
                }
            }
        }

        SectionCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("هشدار موارد فوری 🔴", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                    Text(
                        text = "هنگام همگام‌سازی، اگر مورد فوری جدیدی برسد اعلان محلی با عنوان فارسی ویدئو نشان داده می‌شود.",
                        color = TextSecondary,
                        fontSize = 11.sp,
                        lineHeight = 16.sp,
                    )
                }
                Spacer(Modifier.width(8.dp))
                Switch(checked = notifyCritical, onCheckedChange = onNotifyChange)
            }
        }

        SectionCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("وضعیت اتصال و آخرین همگام‌سازی", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                IconButton(onClick = onRefresh, enabled = !syncing) {
                    if (syncing) {
                        CircularProgressIndicator(modifier = Modifier.width(20.dp).height(20.dp), strokeWidth = 2.dp, color = Primary)
                    } else {
                        Icon(Icons.Filled.Refresh, contentDescription = "همگام‌سازی الان", tint = Primary)
                    }
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .width(9.dp)
                        .height(9.dp)
                        .clip(RoundedCornerShape(50))
                        .background(if (feedUrl.isBlank()) Secondary else Success)
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    text = if (feedUrl.isBlank()) "آفلاین (دادهٔ نمونه)" else "آرشیو GitHub پیکربندی شده",
                    color = TextPrimary,
                    fontSize = 12.sp,
                )
            }
            Spacer(Modifier.height(6.dp))
            Text("آخرین همگام‌سازی (تهران): ${TimeFormat.epochTehranDateTime(lastSync)}", color = TextSecondary, fontSize = 12.sp)
            if (lastError.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                Text("آخرین خطا: $lastError", color = Critical, fontSize = 11.sp, lineHeight = 17.sp)
            }
        }

        SectionCard {
            Text("ترجمهٔ فارسی (دو لایه، رایگان)", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Text(
                text = "به‌صورت پیش‌فرض، عنوان و توضیح عبری هر ویدئو در جمع‌آور (GitHub Actions) به فارسی روان ترجمه می‌شود و نتیجه در feed.json ذخیره می‌شود؛ اپ همین ترجمه را نشان می‌دهد. " +
                    "برای ارتقای ترجمه و «نکته مهم» به سطح خبری هوش مصنوعی، یکی از کلیدهای رایگان GEMINI_API_KEY (Google AI Studio) یا GROQ_API_KEY را در GitHub Secrets بگذارید. " +
                    "متن اصلی عبری برای راستی‌آزمایی در هر کارت زیر «نمایش متن اصلی عبری» در دسترس است.",
                color = TextSecondary,
                fontSize = 11.sp,
                lineHeight = 18.sp,
            )
        }

        SectionCard {
            Text("یادداشت صادقانه دربارهٔ ایکس (X)", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Text(
                text = "این برنامه فقط ایکس و یوتیوب را رصد می‌کند؛ هیچ RSS خبری، Google News یا تلگرامی وجود ندارد. " +
                    "جمع‌آوری خودکار مستقیم از ایکس فقط با توکن رسمی X API v2 (متغیر مخفی X_BEARER_TOKEN) انجام می‌شود؛ بدون توکن، جمع‌آور لایهٔ رایگان موتور جست‌وجوی عمومی (DuckDuckGo/Bing) را برای یافتن لینک‌های ویدئویی x.com امتحان می‌کند که نمایهٔ ناقص و تأخیری دارد و ممکن است مسدود شود. " +
                    "همهٔ ۱۶۳ حساب واقعی ایکس (۵۷ اولویت ۱ + ۱۰۶ اولویت ۲) در تب «حساب‌های ایکس» برای باز کردن دستی پروفایل و جست‌وجوی ویدئوهای همان حساب در اپ X در دسترس‌اند. " +
                    "محتوای داخل ویدئو تماشا نمی‌شود؛ خلاصه و ترجمه بر اساس عنوان و توضیحات است و وضعیت بررسی هر مورد صادقانه در کارت نوشته می‌شود.",
                color = TextSecondary,
                fontSize = 11.sp,
                lineHeight = 18.sp,
            )
        }
        Spacer(Modifier.height(8.dp))
    }
}
