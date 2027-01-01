package com.hebreuosint.monitor

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.hebreuosint.monitor.ui.MainViewModel
import com.hebreuosint.monitor.ui.screens.DashboardScreen
import com.hebreuosint.monitor.ui.screens.FeedScreen
import com.hebreuosint.monitor.ui.screens.PriorityTabScreen
import com.hebreuosint.monitor.ui.screens.SavedScreen
import com.hebreuosint.monitor.ui.screens.SourcesScreen
import com.hebreuosint.monitor.ui.screens.VideosScreen
import com.hebreuosint.monitor.ui.theme.Bg
import com.hebreuosint.monitor.ui.theme.OsintTheme
import com.hebreuosint.monitor.ui.theme.Primary
import com.hebreuosint.monitor.ui.theme.Surface as SurfaceColor
import com.hebreuosint.monitor.ui.theme.TextSecondary

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            OsintTheme {
                CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
                    AppRoot()
                }
            }
        }
    }
}

/** v1.3.0: 7 compact bottom-bar tabs (5 existing + «اولویت ۱» + «اولویت ۲»). */
private data class NavTab(
    val id: String,
    val label: String,
    val desc: String,
    val icon: ImageVector? = null,
    val emoji: String? = null,
)

private val NAV_TABS = listOf(
    NavTab("dashboard", "داشبورد", "داشبورد", icon = Icons.Filled.Home),
    NavTab("feed", "فید اخبار", "فید اخبار", icon = Icons.AutoMirrored.Filled.List),
    NavTab("priority1", "اولویت ۱", "اولویت ۱ — ۵۷ حساب رسمی", emoji = "🥇"),
    NavTab("priority2", "اولویت ۲", "اولویت ۲ — ۱۰۶ خبرنگار، تحلیلگر و سیاستمدار", emoji = "🥈"),
    NavTab("videos", "ویدیوها", "ویدیوها", icon = Icons.Filled.PlayArrow),
    NavTab("saved", "نشان‌ها", "نشان‌شده‌ها", icon = Icons.Filled.Favorite),
    NavTab("sources", "منابع", "منابع و تنظیمات", icon = Icons.Filled.Settings),
)

@Composable
fun AppRoot(vm: MainViewModel = viewModel()) {
    val context = LocalContext.current

    val items by vm.items.collectAsStateWithLifecycle()
    val accounts by vm.accounts.collectAsStateWithLifecycle()
    val syncState by vm.syncState.collectAsStateWithLifecycle()
    val lastSync by vm.lastSync.collectAsStateWithLifecycle()
    val lastError by vm.lastError.collectAsStateWithLifecycle()
    val feedUrl by vm.feedUrl.collectAsStateWithLifecycle()
    val autoSync by vm.autoSync.collectAsStateWithLifecycle()
    val interval by vm.interval.collectAsStateWithLifecycle()
    val notifyCritical by vm.notifyCritical.collectAsStateWithLifecycle()

    var tab by rememberSaveable { mutableStateOf("dashboard") }
    var filterPriority by rememberSaveable { mutableStateOf("all") }
    var filterSource by rememberSaveable { mutableStateOf("all") }
    var filterCategory by rememberSaveable { mutableStateOf("all") }
    var filterEditorial by rememberSaveable { mutableStateOf("all") }
    var filterAngle by rememberSaveable { mutableStateOf("all") }
    var searchQuery by rememberSaveable { mutableStateOf("") }

    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { }

    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            permissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    LaunchedEffect(syncState.message) {
        syncState.message?.let { msg ->
            Toast.makeText(context, msg, Toast.LENGTH_LONG).show()
            vm.clearSyncMessage()
        }
    }

    Scaffold(
        containerColor = Bg,
        bottomBar = {
            CompactBottomBar(current = tab, onSelect = { tab = it })
        }
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .padding(innerPadding)
                .fillMaxSize()
                .background(Bg)
        ) {
            when (tab) {
                "dashboard" -> DashboardScreen(
                    items = items,
                    lastSync = lastSync,
                    lastError = lastError,
                    hasFeedUrl = feedUrl.isNotBlank(),
                    syncing = syncState.syncing,
                    onRefresh = { vm.refresh() },
                    onQuickFilter = { priority, sourceType, category, editorial ->
                        filterPriority = priority ?: "all"
                        filterSource = sourceType ?: "all"
                        filterCategory = category ?: "all"
                        filterEditorial = editorial ?: "all"
                        filterAngle = "all"
                        searchQuery = ""
                        tab = "feed"
                    },
                    onToggleSaved = { vm.toggleSaved(it) },
                )

                "feed" -> FeedScreen(
                    items = items,
                    query = searchQuery,
                    onQueryChange = { searchQuery = it },
                    priorityFilter = filterPriority,
                    onPriorityChange = { filterPriority = it },
                    sourceFilter = filterSource,
                    onSourceChange = { filterSource = it },
                    categoryFilter = filterCategory,
                    onCategoryChange = { filterCategory = it },
                    editorialFilter = filterEditorial,
                    onEditorialChange = { filterEditorial = it },
                    angleFilter = filterAngle,
                    onAngleChange = { filterAngle = it },
                    onToggleSaved = { vm.toggleSaved(it) },
                )

                "priority1" -> PriorityTabScreen(
                    tier = 1,
                    items = items,
                    accounts = accounts,
                    onToggleSaved = { vm.toggleSaved(it) },
                )

                "priority2" -> PriorityTabScreen(
                    tier = 2,
                    items = items,
                    accounts = accounts,
                    onToggleSaved = { vm.toggleSaved(it) },
                )

                "videos" -> VideosScreen(
                    items = items,
                    onToggleSaved = { vm.toggleSaved(it) },
                )

                "saved" -> SavedScreen(
                    items = items,
                    onToggleSaved = { vm.toggleSaved(it) },
                )

                "sources" -> SourcesScreen(
                    accounts = accounts,
                    feedUrl = feedUrl,
                    onSaveFeedUrl = { url ->
                        vm.setFeedUrl(url)
                        vm.refresh()
                    },
                    autoSync = autoSync,
                    onAutoSyncChange = { vm.setAutoSync(it) },
                    intervalMinutes = interval,
                    onIntervalChange = { vm.setInterval(it) },
                    notifyCritical = notifyCritical,
                    onNotifyChange = { vm.setNotifyCritical(it) },
                    lastSync = lastSync,
                    lastError = lastError,
                    syncing = syncState.syncing,
                    onRefresh = { vm.refresh() },
                    onLoadBundled = { vm.loadBundledAgain() },
                )
            }
        }
    }
}

/**
 * v1.3.0 compact bottom navigation: 7 equal-width tabs on a phone screen. Each tab is at
 * least ~50dp wide (360dp / 7), never wraps and uses a 9.5sp single-line label so all seven
 * labels stay crisp and tappable in RTL.
 */
@Composable
private fun CompactBottomBar(current: String, onSelect: (String) -> Unit) {
    Surface(color = SurfaceColor, tonalElevation = 0.dp) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 2.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            NAV_TABS.forEach { spec ->
                val selected = current == spec.id
                val tint = if (selected) Primary else TextSecondary
                Column(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(12.dp))
                        .clickable { onSelect(spec.id) }
                        .padding(vertical = 3.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(50))
                            .background(if (selected) Primary.copy(alpha = 0.18f) else Color.Transparent)
                            .padding(horizontal = 9.dp, vertical = 3.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (spec.emoji != null) {
                            Text(text = spec.emoji, fontSize = 12.sp, lineHeight = 15.sp)
                        } else {
                            Icon(
                                imageVector = spec.icon!!,
                                contentDescription = spec.desc,
                                tint = tint,
                                modifier = Modifier.size(18.dp),
                            )
                        }
                    }
                    Spacer(Modifier.height(1.dp))
                    Text(
                        text = spec.label,
                        color = tint,
                        fontSize = 9.5.sp,
                        lineHeight = 12.sp,
                        maxLines = 1,
                        softWrap = false,
                        overflow = TextOverflow.Ellipsis,
                        fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
                    )
                }
            }
        }
    }
}
