package com.experience.desktopos.system

import android.content.Context
import android.content.SharedPreferences
import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.DesktopSettings
import com.experience.desktopos.model.PinnedList
import com.experience.desktopos.model.RecentApps
import com.experience.desktopos.model.TaskbarPosition
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** The shell's own data: settings, pins, desktop icons, recent apps and first-run flags. */
class DesktopStore(context: Context) {
    private val prefs: SharedPreferences = context.getSharedPreferences("desktop", Context.MODE_PRIVATE)

    private val _settings = MutableStateFlow(readSettings())
    val settings: StateFlow<DesktopSettings> = _settings.asStateFlow()

    private val _taskbarPins = MutableStateFlow(PinnedList.decode(prefs.getString(K_TASKBAR, null)))
    val taskbarPins: StateFlow<List<AppId>> = _taskbarPins.asStateFlow()

    private val _desktopIcons = MutableStateFlow(PinnedList.decode(prefs.getString(K_DESKTOP, null)))
    val desktopIcons: StateFlow<List<AppId>> = _desktopIcons.asStateFlow()

    private val _startPins = MutableStateFlow(PinnedList.decode(prefs.getString(K_START, null)))
    val startPins: StateFlow<List<AppId>> = _startPins.asStateFlow()

    private val _recent = MutableStateFlow(PinnedList.decode(prefs.getString(K_RECENT, null)))
    val recent: StateFlow<List<AppId>> = _recent.asStateFlow()

    private fun readSettings() = DesktopSettings(
        taskbarPosition = runCatching { TaskbarPosition.valueOf(prefs.getString("taskbar_position", null) ?: "") }.getOrDefault(TaskbarPosition.BOTTOM),
        openMaximized = prefs.getBoolean("open_maximized", false),
        clock24h = if (prefs.contains("clock_24h")) prefs.getBoolean("clock_24h", false) else null,
        accentSeed = if (prefs.contains("accent_seed")) prefs.getInt("accent_seed", 0) else null,
        metaKeyOpensStart = prefs.getBoolean("meta_key_start", true),
        showDesktopIcons = prefs.getBoolean("show_desktop_icons", true),
    )

    fun updateSettings(transform: (DesktopSettings) -> DesktopSettings) {
        val s = transform(_settings.value)
        prefs.edit().apply {
            putString("taskbar_position", s.taskbarPosition.name)
            putBoolean("open_maximized", s.openMaximized)
            if (s.clock24h == null) remove("clock_24h") else putBoolean("clock_24h", s.clock24h)
            if (s.accentSeed == null) remove("accent_seed") else putInt("accent_seed", s.accentSeed)
            putBoolean("meta_key_start", s.metaKeyOpensStart)
            putBoolean("show_desktop_icons", s.showDesktopIcons)
        }.apply()
        _settings.value = s
    }

    private fun save(key: String, flow: MutableStateFlow<List<AppId>>, list: List<AppId>) {
        prefs.edit().putString(key, PinnedList.encode(list)).apply()
        flow.value = list
    }

    fun setTaskbarPins(list: List<AppId>) = save(K_TASKBAR, _taskbarPins, list)
    fun setDesktopIcons(list: List<AppId>) = save(K_DESKTOP, _desktopIcons, list)
    fun setStartPins(list: List<AppId>) = save(K_START, _startPins, list)
    fun opened(id: AppId) = save(K_RECENT, _recent, RecentApps.opened(_recent.value, id))

    var wallpaperDone: Boolean
        get() = prefs.getBoolean("wallpaper_done", false)
        set(v) = prefs.edit().putBoolean("wallpaper_done", v).apply()

    var defaultsDone: Boolean
        get() = prefs.getBoolean("defaults_done", false)
        set(v) = prefs.edit().putBoolean("defaults_done", v).apply()

    /**
     * Experience Updater was added once to the pins (shell 1.0.1). A desktop set up by the 1.0 shell
     * gets it then; afterwards the user may remove it and it is never added again.
     */
    var updaterPinDone: Boolean
        get() = prefs.getBoolean("updater_pin_done", false)
        set(v) = prefs.edit().putBoolean("updater_pin_done", v).apply()

    /** The freeform switches were turned on once (see SetupState.windowSetupDone). */
    var windowSetupDone: Boolean
        get() = prefs.getBoolean("window_setup_done", false)
        set(v) = prefs.edit().putBoolean("window_setup_done", v).apply()

    /** Counter for cascading new windows. */
    fun nextCascade(): Int {
        val n = prefs.getInt("cascade", 0)
        prefs.edit().putInt("cascade", n + 1).apply()
        return n
    }

    private companion object {
        const val K_TASKBAR = "taskbar_pins"
        const val K_DESKTOP = "desktop_icons"
        const val K_START = "start_pins"
        const val K_RECENT = "recent_apps"
    }
}
