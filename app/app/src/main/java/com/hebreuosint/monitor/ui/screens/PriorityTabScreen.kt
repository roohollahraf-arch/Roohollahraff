package com.hebreuosint.monitor.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import com.hebreuosint.monitor.data.EditorialStatuses
import com.hebreuosint.monitor.data.FeedItem
import com.hebreuosint.monitor.data.Priorities
import com.hebreuosint.monitor.data.PriorityTiers
import com.hebreuosint.monitor.data.XAccount
import com.hebreuosint.monitor.ui.components.EmptyState
import com.hebreuosint.monitor.ui.components.FeedItemCard
import com.hebreuosint.monitor.ui.components.ScreenHeader
import com.hebreuosint.monitor.ui.components.SelectChip
import com.hebreuosint.monitor.ui.theme.Critical
import com.hebreuosint.monitor.ui.theme.High
import com.hebreuosint.monitor.ui.theme.Medium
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

/**
 * v1.3.0 — dedicated tab for one priority tier of the 163-account source bank.
 *
 * Two sub-views (segmented switch):
 *  1) «اخبار زنده» — every live feed post whose author handle (parsed from the post URL) belongs
 *     to this tier, with summary cards, search, sub-category / priority / editorial filters and
 *     an optional single-account filter pill; reuses the full [FeedItemCard].
 *  2) «فهرست منابع» — the full account directory of this tier from sources_x.json, grouped by
 *     sub-category, with search, active/inactive status, live post counts and two actions:
 *     «نمایش اخبار این حساب» (jumps to the live view filtered to that handle) and
 *     «باز کردن در ایکس».
 */
@Composable
fun PriorityTabScreen(
    tier: Int,
    items: List<FeedItem>,
    accounts: List<XAccount>,
    onToggleSaved: (FeedItem) -> Unit,
) {
    val tierAccounts = remember(accounts, tier) {
        accounts.filter { it.priorityTier == tier }
    }
    val handleToAccount = remember(tierAccounts) {
        tierAccounts.associateBy { it.handle.lowercase().removePrefix("@") }
    }
    val tierItems = remember(items, handleToAccount) {
        if (handleToAccount.isEmpty()) emptyList()
        else items.filter { handleToAccount.containsKey(it.authorHandle) }
    }
    val postCountByHandle = remember(tierItems) {
        tierItems.groupingBy { it.authorHandle }.eachCount()
    }
    val subOrder = remember(tierAccounts, tier) {
        val base = PriorityTiers.subCategoryOrder(tier)
        val extra = tierAccounts.map { it.subCategory }.filter { it.isNotBlank() && it !in base }.distinct()
        base.filter { sc -> tierAccounts.any { it.subCategory == sc } } + extra
    }

    var segment by rememberSaveable(tier) { mutableStateOf(0) } // 0 = live news, 1 = directory
    var query by rememberSaveable(tier) { mutableStateOf("") }
    var dirQuery by rememberSaveable(tier) { mutableStateOf("") }
    var subCat by rememberSaveable(tier) { mutableStateOf("all") }
    var prio by rememberSaveable(tier) { mutableStateOf("all") }
    var edStatus by rememberSaveable(tier) { mutableStateOf("all") }
    var accountFilter by rememberSaveable(tier) { mutableStateOf("") }

    val fa = TimeFormat

    Column(modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        ScreenHeader(
            title = PriorityTiers.title(tier),
            subtitle = PriorityTiers.subtitle(tier),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SelectChip(
                text = "📰 اخبار زنده (${fa.toFaDigits(tierItems.size.toString())})",
                selected = segment == 0,
                onClick = { segment = 0 },
            )
            SelectChip(
                text = "📚 فهرست منابع (${fa.toFaDigits(tierAccounts.size.toString())})",
                selected = segment == 1,
                onClick = { segment = 1 },
            )
        }
        Spacer(Modifier.height(6.dp))

        if (segment == 0) {
            // ---------------- live news sub-view ----------------
            val filtered = remember(tierItems, handleToAccount, query, subCat, prio, edStatus, accountFilter) {
                val q = query.trim().lowercase().removePrefix("@")
                tierItems.filter { item ->
                    val acc = handleToAccount[item.authorHandle]
                    val matchHandle = accountFilter.isBlank() || item.authorHandle == accountFilter
                    val matchSub = subCat == "all" || (acc != null && acc.subCategory == subCat)
                    val matchPrio = prio == "all" || item.priority == prio
                    val matchEd = edStatus == "all" || item.editorialStatus.equals(edStatus, ignoreCase = true)
                    val matchQuery = q.isEmpty() ||
                        item.titleFa.lowercase().contains(q) ||
                        item.summaryFa.lowercase().contains(q) ||
                        item.noteFa.lowercase().contains(q) ||
                        item.title.lowercase().contains(q) ||
                        item.summary.lowercase().contains(q) ||
                        item.sourceName.lowercase().contains(q) ||
                        item.sourceNameFa.lowercase().contains(q) ||
                        item.authorHandle.contains(q) ||
                        (acc != null && (
                            acc.name.lowercase().contains(q) ||
                                acc.affiliation.lowercase().contains(q) ||
                                acc.focus.lowercase().contains(q)
                            )) ||
                        item.matchedKeywords.any { it.lowercase().contains(q) }
                    matchHandle && matchSub && matchPrio && matchEd && matchQuery
                }
            }
            val urgentCount = remember(tierItems) { tierItems.count { it.priority == Priorities.CRITICAL } }
            val activeAccountsCount = remember(postCountByHandle) { postCountByHandle.size }
            val latestItem = remember(tierItems) {
                tierItems.maxByOrNull { TimeFormat.parseIso(it.publishedAt)?.toInstant()?.toEpochMilli() ?: 0L }
            }
            val subCounts = remember(tierItems, handleToAccount) {
                tierItems.groupingBy { handleToAccount[it.authorHandle]?.subCategory ?: "" }.eachCount()
            }
            val prioCounts = remember(tierItems) {
                tierItems.groupingBy { it.priority }.eachCount()
            }
            val edCounts = remember(tierItems) {
                tierItems.groupingBy { it.editorialStatus.uppercase() }.eachCount()
            }
            val activeFilterAccount = handleToAccount[accountFilter]

            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(top = 2.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                item(key = "p${tier}_summary") {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                            TierStatBox(
                                value = fa.toFaDigits(tierItems.size.toString()),
                                label = "پست زندهٔ این سطح",
                                accent = Primary,
                                modifier = Modifier.weight(1f),
                            )
                            TierStatBox(
                                value = fa.toFaDigits(urgentCount.toString()),
                                label = "🔴 فوری",
                                accent = Critical,
                                modifier = Modifier.weight(1f),
                            )
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                            TierStatBox(
                                value = fa.toFaDigits(activeAccountsCount.toString()) + " از " + fa.toFaDigits(tierAccounts.size.toString()),
                                label = "حساب دارای پست",
                                accent = Secondary,
                                modifier = Modifier.weight(1f),
                            )
                            TierStatBox(
                                value = if (latestItem != null) TimeFormat.tehranDateTime(latestItem.publishedAt) else "—",
                                label = "آخرین خبر (تهران)",
                                accent = Success,
                                modifier = Modifier.weight(1f),
                                valueIsText = true,
                            )
                        }
                    }
                }

                item(key = "p${tier}_search") {
                    OutlinedTextField(
                        value = query,
                        onValueChange = { query = it },
                        singleLine = true,
                        placeholder = { Text("جستجو در عنوان و خلاصهٔ فارسی، متن عبری، نام حساب یا @handle…", fontSize = 12.sp) },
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
                }

                item(key = "p${tier}_chips") {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            item { SelectChip("همه زیردسته‌ها", subCat == "all", { subCat = "all" }) }
                            subOrder.forEach { sc ->
                                item(key = "sc_$sc") {
                                    SelectChip(
                                        text = "${PriorityTiers.subCategoryShortLabel(sc)} (${fa.toFaDigits((subCounts[sc] ?: 0).toString())})",
                                        selected = subCat == sc,
                                        onClick = { subCat = sc },
                                    )
                                }
                            }
                        }
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            item { SelectChip("همه اولویت‌ها", prio == "all", { prio = "all" }) }
                            Priorities.all.forEach { p ->
                                item(key = "pp_$p") {
                                    SelectChip(
                                        text = "${Priorities.emoji(p)} ${Priorities.shortLabel(p)} (${fa.toFaDigits((prioCounts[p] ?: 0).toString())})",
                                        selected = prio == p,
                                        onClick = { prio = p },
                                    )
                                }
                            }
                        }
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            item { SelectChip("همه وضعیت‌های تحریریه", edStatus == "all", { edStatus = "all" }) }
                            listOf(
                                EditorialStatuses.ACTIVE,
                                EditorialStatuses.REVIEW,
                                EditorialStatuses.ARCHIVE,
                            ).forEach { st ->
                                item(key = "pe_$st") {
                                    SelectChip(
                                        text = "${EditorialStatuses.label(st)} (${fa.toFaDigits((edCounts[st] ?: 0).toString())})",
                                        selected = edStatus == st,
                                        onClick = { edStatus = st },
                                    )
                                }
                            }
                        }
                        if (accountFilter.isNotBlank()) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Box(
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(50))
                                        .background(Primary.copy(alpha = 0.2f))
                                        .border(1.dp, Primary, RoundedCornerShape(50))
                                        .clickable { accountFilter = "" }
                                        .padding(horizontal = 12.dp, vertical = 6.dp)
                                ) {
                                    Text(
                                        text = "حساب: @$accountFilter" +
                                            (if (activeFilterAccount != null && activeFilterAccount.name.isNotBlank()) " — ${activeFilterAccount.name}" else "") +
                                            "  ✕",
                                        color = TextPrimary,
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.Bold,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                        }
                        Text(
                            text = "${fa.toFaDigits(filtered.size.toString())} مورد مطابق فیلتر",
                            color = TextSecondary,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }

                if (filtered.isEmpty()) {
                    item(key = "p${tier}_empty") {
                        EmptyState(
                            icon = "🔍",
                            title = "موردی با این فیلترها پیدا نشد",
                            hint = if (tierItems.isEmpty()) {
                                "هنوز پستی از حساب‌های این سطح در فید فعلی نیست. فید را از داشبورد به‌روزرسانی کنید یا آدرس آرشیو GitHub را در «منابع و تنظیمات» وارد کنید."
                            } else {
                                "فیلترها را پاک کنید یا عبارت جست‌وجو را کوتاه‌تر کنید."
                            },
                        )
                    }
                } else {
                    items(filtered, key = { "p${tier}_${it.id}" }) { item ->
                        FeedItemCard(item = item, onToggleSaved = { onToggleSaved(item) })
                    }
                }
            }
        } else {
            // ---------------- account directory sub-view ----------------
            val dirAccounts = remember(tierAccounts, dirQuery) {
                val q = dirQuery.trim().lowercase().removePrefix("@")
                if (q.isEmpty()) tierAccounts
                else tierAccounts.filter { acc ->
                    acc.handle.lowercase().contains(q) ||
                        acc.name.lowercase().contains(q) ||
                        acc.affiliation.lowercase().contains(q) ||
                        acc.focus.lowercase().contains(q) ||
                        acc.sourceType.lowercase().contains(q) ||
                        acc.subCategory.lowercase().contains(q) ||
                        acc.status.lowercase().contains(q) ||
                        acc.videoHistory.lowercase().contains(q)
                }
            }
            val grouped = remember(dirAccounts, subOrder) {
                val out = ArrayList<Pair<String, List<XAccount>>>()
                subOrder.forEach { sc ->
                    val list = dirAccounts.filter { it.subCategory == sc }
                    if (list.isNotEmpty()) out.add(sc to list)
                }
                val others = dirAccounts.filter { it.subCategory.isBlank() || it.subCategory !in subOrder }
                if (others.isNotEmpty()) out.add("سایر حساب‌ها" to others)
                out
            }

            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(top = 2.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item(key = "p${tier}_dirsearch") {
                    OutlinedTextField(
                        value = dirQuery,
                        onValueChange = { dirQuery = it },
                        singleLine = true,
                        placeholder = { Text("جستجو در نام فارسی/عبری، @handle، نقش، وابستگی یا حوزهٔ تخصصی…", fontSize = 12.sp) },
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
                }
                item(key = "p${tier}_dircount") {
                    Text(
                        text = "${fa.toFaDigits(dirAccounts.size.toString())} حساب از ${fa.toFaDigits(tierAccounts.size.toString())} حساب این سطح" +
                            (if (dirQuery.isNotBlank()) " (فیلترشده)" else "") +
                            " • ${fa.toFaDigits(grouped.size.toString())} زیردسته",
                        color = TextSecondary,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
                if (grouped.isEmpty()) {
                    item(key = "p${tier}_dirempty") {
                        EmptyState(
                            icon = "🔍",
                            title = "حسابی پیدا نشد",
                            hint = "عبارت جست‌وجو را تغییر دهید یا آن را پاک کنید.",
                        )
                    }
                } else {
                    grouped.forEach { (sub, list) ->
                        item(key = "p${tier}_hdr_$sub") {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(top = 4.dp)
                            ) {
                                Text(
                                    text = if (sub.isBlank() || sub == "سایر حساب‌ها") sub.ifBlank { "سایر حساب‌ها" } else sub,
                                    color = TextPrimary,
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Bold,
                                    modifier = Modifier.weight(1f),
                                )
                                Text(
                                    text = "${fa.toFaDigits(list.size.toString())} حساب",
                                    color = Primary,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Bold,
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(50))
                                        .background(Primary.copy(alpha = 0.14f))
                                        .padding(horizontal = 8.dp, vertical = 2.dp),
                                )
                            }
                        }
                        items(list, key = { "p${tier}_acc_${it.handle}" }) { acc ->
                            PriorityAccountCard(
                                acc = acc,
                                postCount = postCountByHandle[acc.handle.lowercase().removePrefix("@")] ?: 0,
                                onShowNews = {
                                    accountFilter = acc.handle.lowercase().removePrefix("@")
                                    subCat = "all"
                                    prio = "all"
                                    edStatus = "all"
                                    query = ""
                                    segment = 0
                                },
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun TierStatBox(
    value: String,
    label: String,
    accent: Color,
    modifier: Modifier = Modifier,
    valueIsText: Boolean = false,
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .background(SurfaceVariant.copy(alpha = 0.55f))
            .border(1.dp, Outline, RoundedCornerShape(14.dp))
            .padding(vertical = 10.dp, horizontal = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            text = value,
            color = accent,
            fontSize = if (valueIsText) 14.sp else 19.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        Spacer(Modifier.height(2.dp))
        Text(text = label, color = TextSecondary, fontSize = 10.sp, maxLines = 1)
    }
}

@Composable
private fun PriorityAccountCard(
    acc: XAccount,
    postCount: Int,
    onShowNews: () -> Unit,
) {
    val context = LocalContext.current
    val statusColor = when {
        acc.isInactive -> Critical
        acc.isWatch -> Medium
        else -> Success
    }
    val statusLabel = PriorityTiers.statusLabel(acc)
    val borderColor = if (acc.isInactive) Critical.copy(alpha = 0.55f) else Outline

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(Surface)
            .border(1.dp, borderColor, RoundedCornerShape(14.dp))
            .padding(12.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = acc.name.ifBlank { "@${acc.handle}" },
                    color = TextPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = "@${acc.handle}",
                    color = Secondary,
                    fontSize = 11.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(6.dp))
            Text(
                text = statusLabel,
                color = statusColor,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier
                    .clip(RoundedCornerShape(50))
                    .background(statusColor.copy(alpha = 0.16f))
                    .border(1.dp, statusColor.copy(alpha = 0.55f), RoundedCornerShape(50))
                    .padding(horizontal = 8.dp, vertical = 3.dp),
            )
        }
        Spacer(Modifier.height(6.dp))
        Row(
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            modifier = Modifier.horizontalScroll(rememberScrollState()),
        ) {
            if (acc.subCategory.isNotBlank()) {
                AccountPill(
                    text = PriorityTiers.subCategoryShortLabel(acc.subCategory),
                    color = Primary,
                )
            }
            if (acc.sourceType.isNotBlank()) {
                AccountPill(text = acc.sourceType, color = TextSecondary)
            }
            if (acc.relevance.isNotBlank()) {
                AccountPill(text = "ارتباط: ${acc.relevance}", color = TextSecondary)
            }
        }
        if (acc.affiliation.isNotBlank()) {
            Spacer(Modifier.height(5.dp))
            Text(
                text = "🏛 نقش/وابستگی: ${acc.affiliation}",
                color = TextPrimary,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
        }
        if (acc.focus.isNotBlank()) {
            Spacer(Modifier.height(4.dp))
            Row(
                horizontalArrangement = Arrangement.spacedBy(5.dp),
                modifier = Modifier.horizontalScroll(rememberScrollState()),
            ) {
                PriorityTiers.splitFocus(acc.focus).forEach { tag ->
                    AccountPill(text = "🎯 $tag", color = TextSecondary)
                }
            }
        }
        if (acc.status.isNotBlank() && acc.status != statusLabel) {
            Spacer(Modifier.height(4.dp))
            Text(
                text = "وضعیت منبع: ${acc.status}",
                color = if (acc.isInactive) Critical else TextSecondary,
                fontSize = 11.sp,
                lineHeight = 16.sp,
            )
        }
        Spacer(Modifier.height(6.dp))
        Text(
            text = if (postCount > 0) {
                "📰 ${TimeFormat.toFaDigits(postCount.toString())} پست زنده در فید فعلی"
            } else {
                "📰 بدون پست در فید فعلی"
            },
            color = if (postCount > 0) Success else TextSecondary,
            fontSize = 11.sp,
            fontWeight = FontWeight.Medium,
        )
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(Primary.copy(alpha = 0.2f))
                    .clickable { onShowNews() }
                    .padding(horizontal = 12.dp, vertical = 7.dp)
            ) {
                Text(
                    text = "نمایش اخبار این حساب",
                    color = Primary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceVariant)
                    .clickable {
                        val url = acc.url.ifBlank { "https://x.com/${acc.handle}" }
                        Intents.openUrl(context, url)
                    }
                    .padding(horizontal = 12.dp, vertical = 7.dp)
            ) {
                Text(
                    text = "باز کردن در ایکس",
                    color = TextPrimary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }
    }
}

@Composable
private fun AccountPill(text: String, color: Color) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(color.copy(alpha = 0.13f))
            .padding(horizontal = 7.dp, vertical = 2.dp)
    ) {
        Text(text = text, color = color, fontSize = 10.sp, maxLines = 1)
    }
}
