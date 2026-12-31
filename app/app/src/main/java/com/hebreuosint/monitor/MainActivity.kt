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
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.runtime.CompositionLocalProvider
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.hebreuosint.monitor.data.SourcesRepository
import com.hebreuosint.monitor.ui.MainViewModel
import com.hebreuosint.monitor.ui.screens.DashboardScreen
import com.hebreuosint.monitor.ui.screens.FeedScreen
import com.hebreuosint.monitor.ui.screens.SavedScreen
import com.hebreuosint.monitor.ui.screens.SourcesScreen
import com.hebreuosint.monitor.ui.screens.VideosScreen
import com.hebreuosint.monitor.ui.theme.Bg
import com.hebreuosint.monitor.ui.theme.OsintTheme
import com.hebreuosint.monitor.ui.theme.Primary
import com.hebreuosint.monitor.ui.theme.Surface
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

@Composable
fun AppRoot(vm: MainViewModel = viewModel()) {
    val context = LocalContext.current

    val items by vm.items.collectAsStateWithLifecycle()
    val syncState by vm.syncState.collectAsStateWithLifecycle()
    val lastSync by vm.lastSync.collectAsStateWithLifecycle()
    val lastError by vm.lastError.collectAsStateWithLifecycle()
    val feedUrl by vm.feedUrl.collectAsStateWithLifecycle()
    val autoSync by vm.autoSync.collectAsStateWithLifecycle()
    val interval by vm.interval.collectAsStateWithLifecycle()
    val notifyCritical by vm.notifyCritical.collectAsStateWithLifecycle()

    val accounts = remember { SourcesRepository.loadXAccounts(context) }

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
            NavigationBar(containerColor = Surface, tonalElevation = 0.dp) {
                val navColors = NavigationBarItemDefaults.colors(
                    selectedIconColor = Primary,
                    selectedTextColor = Primary,
                    indicatorColor = Primary.copy(alpha = 0.18f),
                    unselectedIconColor = TextSecondary,
                    unselectedTextColor = TextSecondary,
                )
                NavigationBarItem(
                    selected = tab == "dashboard",
                    onClick = { tab = "dashboard" },
                    icon = { Icon(Icons.Filled.Home, contentDescription = "داشبورد") },
                    label = { Text("داشبورد", fontSize = 10.sp) },
                    colors = navColors,
                )
                NavigationBarItem(
                    selected = tab == "feed",
                    onClick = { tab = "feed" },
                    icon = { Icon(Icons.AutoMirrored.Filled.List, contentDescription = "فید اخبار") },
                    label = { Text("فید اخبار", fontSize = 10.sp) },
                    colors = navColors,
                )
                NavigationBarItem(
                    selected = tab == "videos",
                    onClick = { tab = "videos" },
                    icon = { Icon(Icons.Filled.PlayArrow, contentDescription = "ویدیوها") },
                    label = { Text("ویدیوها", fontSize = 10.sp) },
                    colors = navColors,
                )
                NavigationBarItem(
                    selected = tab == "saved",
                    onClick = { tab = "saved" },
                    icon = { Icon(Icons.Filled.Favorite, contentDescription = "نشان‌شده‌ها") },
                    label = { Text("نشان‌شده‌ها", fontSize = 10.sp) },
                    colors = navColors,
                )
                NavigationBarItem(
                    selected = tab == "sources",
                    onClick = { tab = "sources" },
                    icon = { Icon(Icons.Filled.Settings, contentDescription = "منابع و تنظیمات") },
                    label = { Text("منابع", fontSize = 10.sp) },
                    colors = navColors,
                )
            }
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
