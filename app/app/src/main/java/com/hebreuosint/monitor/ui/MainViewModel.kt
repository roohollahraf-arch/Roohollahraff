package com.hebreuosint.monitor.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.hebreuosint.monitor.data.AppDatabase
import com.hebreuosint.monitor.data.FeedItem
import com.hebreuosint.monitor.data.Repository
import com.hebreuosint.monitor.data.SettingsStore
import com.hebreuosint.monitor.data.SourcesRepository
import com.hebreuosint.monitor.data.XAccount
import com.hebreuosint.monitor.data.toModel
import com.hebreuosint.monitor.util.Notifier
import com.hebreuosint.monitor.util.TimeFormat
import com.hebreuosint.monitor.work.SyncWorker
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class SyncUiState(
    val syncing: Boolean = false,
    val message: String? = null,
    val isError: Boolean = false,
)

class MainViewModel(app: Application) : AndroidViewModel(app) {

    private val db = AppDatabase.get(app)
    private val dao = db.feedDao()
    private val repo = Repository(app, db)
    val settings = SettingsStore(app)

    val items: StateFlow<List<FeedItem>> = dao.observeAll()
        .map { list -> list.map { it.toModel() } }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    /** v1.3.0: 163-account two-tier directory (bundled asset + live GitHub refresh when reachable). */
    private val _accounts = MutableStateFlow<List<XAccount>>(emptyList())
    val accounts: StateFlow<List<XAccount>> = _accounts.asStateFlow()

    private val _syncState = MutableStateFlow(SyncUiState())
    val syncState: StateFlow<SyncUiState> = _syncState.asStateFlow()

    private val _lastSync = MutableStateFlow(settings.lastSyncAt)
    val lastSync: StateFlow<Long> = _lastSync.asStateFlow()

    private val _lastError = MutableStateFlow(settings.lastSyncError)
    val lastError: StateFlow<String> = _lastError.asStateFlow()

    private val _feedUrl = MutableStateFlow(settings.feedUrl)
    val feedUrl: StateFlow<String> = _feedUrl.asStateFlow()

    private val _autoSync = MutableStateFlow(settings.autoSync)
    val autoSync: StateFlow<Boolean> = _autoSync.asStateFlow()

    private val _interval = MutableStateFlow(settings.syncIntervalMinutes)
    val interval: StateFlow<Int> = _interval.asStateFlow()

    private val _notifyCritical = MutableStateFlow(settings.notifyCritical)
    val notifyCritical: StateFlow<Boolean> = _notifyCritical.asStateFlow()

    init {
        viewModelScope.launch {
            // First launch: give the user a ready dataset from the bundled snapshot.
            repo.seedFromAssetsIfEmpty()
        }
        // v1.3.0: load the 163-account directory (cached live copy or bundled asset),
        // then try a silent live refresh of collector/sources_x.json in the background.
        viewModelScope.launch {
            _accounts.value = withContext(Dispatchers.IO) {
                SourcesRepository.loadXAccounts(getApplication())
            }
        }
        viewModelScope.launch {
            val live = withContext(Dispatchers.IO) {
                SourcesRepository.syncLiveAccounts(getApplication())
            }
            if (live != null && live.isNotEmpty()) _accounts.value = live
        }
    }

    /** v1.3.0: refresh the account directory from GitHub; keeps the current list on failure. */
    private suspend fun refreshAccountsLive() {
        val live = withContext(Dispatchers.IO) {
            SourcesRepository.syncLiveAccounts(getApplication())
        }
        if (live != null && live.isNotEmpty()) _accounts.value = live
    }

    fun clearSyncMessage() {
        _syncState.value = _syncState.value.copy(message = null)
    }

    fun refresh() {
        if (_syncState.value.syncing) return
        viewModelScope.launch {
            _syncState.value = SyncUiState(syncing = true)
            val url = settings.feedUrl
            if (url.isBlank()) {
                val n = repo.loadBundledSnapshot()
                if (n > 0) {
                    settings.lastSyncCount = n
                    _lastSync.value = System.currentTimeMillis()
                    _lastError.value = ""
                    settings.lastSyncError = ""
                    _syncState.value = SyncUiState(
                        syncing = false,
                        message = "دادهٔ نمونهٔ همراه اپ بارگذاری شد (${TimeFormat.toFaDigits(n.toString())} مورد). برای دریافت زنده، آدرس آرشیو GitHub را در «منابع و تنظیمات» وارد کنید.",
                        isError = false,
                    )
                } else {
                    _syncState.value = SyncUiState(
                        syncing = false,
                        message = "دادهٔ نمونه در دسترس نیست",
                        isError = true,
                    )
                }
                return@launch
            }
            val res = repo.syncFromUrl(url)
            if (res.ok) {
                val now = System.currentTimeMillis()
                settings.lastSyncAt = now
                settings.lastSyncError = ""
                settings.lastSyncCount = res.count
                settings.lastSyncNewCount = res.newCount
                settings.lastSyncNewCritical = res.newCritical
                _lastSync.value = now
                _lastError.value = ""
                if (settings.notifyCritical && res.newCritical > 0) {
                    Notifier.notifyCritical(getApplication(), res.newCritical, res.firstCriticalTitleFa)
                }
                refreshAccountsLive()
                val msg = if (res.newCount > 0) {
                    "همگام‌سازی موفق: ${TimeFormat.toFaDigits(res.count.toString())} مورد، ${TimeFormat.toFaDigits(res.newCount.toString())} مورد جدید"
                } else {
                    "همگام‌سازی موفق: ${TimeFormat.toFaDigits(res.count.toString())} مورد به‌روز است"
                }
                _syncState.value = SyncUiState(syncing = false, message = msg, isError = false)
            } else {
                val err = res.error ?: "خطای ناشناخته"
                settings.lastSyncError = err
                _lastError.value = err
                _syncState.value = SyncUiState(
                    syncing = false,
                    message = "خطای همگام‌سازی: $err",
                    isError = true,
                )
            }
        }
    }

    fun toggleSaved(item: FeedItem) {
        viewModelScope.launch {
            val newValue = !item.saved
            dao.setSaved(item.id, newValue, if (newValue) System.currentTimeMillis() else 0L)
        }
    }

    fun setFeedUrl(url: String) {
        settings.feedUrl = url
        _feedUrl.value = settings.feedUrl
    }

    fun setAutoSync(enabled: Boolean) {
        settings.autoSync = enabled
        _autoSync.value = enabled
        if (enabled) SyncWorker.schedule(getApplication(), settings.syncIntervalMinutes)
        else SyncWorker.cancel(getApplication())
    }

    fun setInterval(minutes: Int) {
        settings.syncIntervalMinutes = minutes
        _interval.value = settings.syncIntervalMinutes
        if (settings.autoSync) SyncWorker.schedule(getApplication(), settings.syncIntervalMinutes)
    }

    fun setNotifyCritical(enabled: Boolean) {
        settings.notifyCritical = enabled
        _notifyCritical.value = enabled
    }

    fun loadBundledAgain() {
        viewModelScope.launch {
            val n = repo.loadBundledSnapshot()
            _syncState.value = SyncUiState(
                syncing = false,
                message = if (n > 0) "دادهٔ نمونه بارگذاری شد (${TimeFormat.toFaDigits(n.toString())} مورد)" else "دادهٔ نمونه پیدا نشد",
                isError = n == 0,
            )
        }
    }
}
