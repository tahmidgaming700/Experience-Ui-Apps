package com.experience.tvlauncher

import android.app.Application
import android.content.Context
import android.media.tv.TvInputManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.experience.tvlauncher.data.AppVisual
import com.experience.tvlauncher.data.AppsRepository
import com.experience.tvlauncher.data.HomePrefs
import com.experience.tvlauncher.model.HomeCustomization
import com.experience.tvlauncher.model.HomeModel
import com.experience.tvlauncher.model.HomeRow
import com.experience.tvlauncher.model.RowContent
import com.experience.tvlauncher.model.TvApp
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

enum class NetStatus { WIFI, ETHERNET, OTHER, NONE }

/** A TV input (HDMI, tuner) offered in the Inputs panel. */
data class TvInputItem(val id: String, val label: String, val passthrough: Boolean)

data class HomeState(
    val rows: List<RowContent> = emptyList(),
    val visuals: Map<String, AppVisual> = emptyMap(),
    val apps: List<TvApp> = emptyList(),
    val customization: HomeCustomization = HomeCustomization(),
    val loaded: Boolean = false,
)

class HomeViewModel(app: Application) : AndroidViewModel(app) {
    private val repo = AppsRepository(app, viewModelScope)
    private val prefs = HomePrefs(app)
    private val custom = MutableStateFlow(prefs.load())

    val state: StateFlow<HomeState> = combine(repo.apps, repo.visuals, custom) { apps, visuals, c ->
        HomeState(HomeModel.rows(apps, c, app.packageName), visuals, apps, c, loaded = apps.isNotEmpty())
    }.stateIn(viewModelScope, SharingStarted.Eagerly, HomeState())

    private val _net = MutableStateFlow(NetStatus.NONE)
    val net: StateFlow<NetStatus> = _net.asStateFlow()
    private val _inputs = MutableStateFlow<List<TvInputItem>>(emptyList())
    val inputs: StateFlow<List<TvInputItem>> = _inputs.asStateFlow()

    private val connectivity = app.getSystemService(ConnectivityManager::class.java)
    private val netCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
            _net.value = when {
                caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> NetStatus.ETHERNET
                caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> NetStatus.WIFI
                else -> NetStatus.OTHER
            }
        }
        override fun onLost(network: Network) { _net.value = NetStatus.NONE }
    }

    init {
        repo.start()
        runCatching { connectivity?.registerDefaultNetworkCallback(netCallback) }
        refreshInputs()
        // Forget uninstalled apps.
        viewModelScope.launch {
            repo.apps.collect { list ->
                if (list.isEmpty()) return@collect
                val pruned = HomeModel.prune(custom.value, list.map { it.key }.toSet())
                if (pruned != custom.value) update { pruned }
            }
        }
    }

    fun refreshInputs() {
        val ctx: Context = getApplication()
        val tim = ctx.getSystemService(TvInputManager::class.java)
        _inputs.value = runCatching { tim?.tvInputList.orEmpty() }.getOrDefault(emptyList())
            .filter { runCatching { !it.isHidden(ctx) }.getOrDefault(true) }
            .map { TvInputItem(it.id, it.loadCustomLabel(ctx)?.toString() ?: it.loadLabel(ctx).toString(), it.isPassthroughInput) }
    }

    fun launchIntent(app: TvApp) = repo.launchIntent(app)

    private fun update(f: (HomeCustomization) -> HomeCustomization) {
        val next = f(custom.value)
        custom.value = next
        prefs.save(next)
    }

    fun toggleFavourite(key: String) = update { HomeModel.toggleFavourite(it, key) }
    fun hide(key: String) = update { HomeModel.hide(it, key) }
    fun unhide(key: String) = update { it.copy(hidden = it.hidden - key) }
    fun setRowHidden(row: HomeRow, hidden: Boolean) =
        update { it.copy(hiddenRows = if (hidden) it.hiddenRows + row else it.hiddenRows - row) }
    fun resetOrder() = update { it.copy(order = emptyMap()) }

    /** Moves [key] by [delta] in [row], given the keys as currently shown. */
    fun move(row: HomeRow, shown: List<String>, key: String, delta: Int) = update {
        val next = HomeModel.move(shown, key, delta)
        if (row == HomeRow.FAVOURITES) it.copy(favourites = next) else it.copy(order = it.order + (row to next))
    }

    /** Restores [row] to [keys] (the order before a cancelled move). */
    fun setRowOrder(row: HomeRow, keys: List<String>) = update {
        if (row == HomeRow.FAVOURITES) it.copy(favourites = keys) else it.copy(order = it.order + (row to keys))
    }

    override fun onCleared() {
        repo.stop()
        runCatching { connectivity?.unregisterNetworkCallback(netCallback) }
    }
}
