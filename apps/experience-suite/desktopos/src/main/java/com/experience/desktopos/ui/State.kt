package com.experience.desktopos.ui

import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.AppInfo
import com.experience.desktopos.model.BatteryStatus
import com.experience.desktopos.model.DesktopSettings
import com.experience.desktopos.model.Limitation
import com.experience.desktopos.model.NetworkStatus
import com.experience.desktopos.model.TaskbarItem
import com.experience.desktopos.model.VolumeStatus

/** System tray contents. [notificationCount] null = the count is unavailable. */
data class TrayState(
    val time: String = "",
    val date: String = "",
    val battery: BatteryStatus = BatteryStatus(present = false, percent = 0, charging = false),
    val network: NetworkStatus = NetworkStatus(),
    val volume: VolumeStatus = VolumeStatus(),
    val notificationCount: Int? = null,
)

/** Everything the desktop screen shows. */
data class DesktopUiState(
    val settings: DesktopSettings = DesktopSettings(),
    val desktopIcons: List<AppInfo> = emptyList(),
    val taskbar: List<TaskbarItem> = emptyList(),
    val tray: TrayState = TrayState(),
    /** Shown once at the top of the desktop when features are limited (e.g. sideloaded). */
    val notice: String? = null,
    /** The shell may force-stop apps (FORCE_STOP_PACKAGES); per app see TaskbarItem.canForceStop. */
    val canForceStop: Boolean = false,
    val taskbarPins: List<AppId> = emptyList(),
)

/** Desktop and taskbar callbacks. Defaults do nothing (previews, tests). */
data class DesktopActions(
    val openApp: (AppId) -> Unit = {},
    val taskbarClick: (TaskbarItem) -> Unit = {},
    val toggleStart: () -> Unit = {},
    val openSearch: () -> Unit = {},
    val pinToTaskbar: (AppId, Boolean) -> Unit = { _, _ -> },
    val removeFromDesktop: (AppId) -> Unit = {},
    val sortDesktop: () -> Unit = {},
    val appInfo: (String) -> Unit = {},
    /** Force-stops a package (after the user confirmed). */
    val forceStop: (String) -> Unit = {},
    val changeWallpaper: () -> Unit = {},
    val restoreWallpaper: () -> Unit = {},
    val displaySettings: () -> Unit = {},
    val personalize: () -> Unit = {},
    val systemSettings: () -> Unit = {},
    val openFiles: () -> Unit = {},
    val notifications: () -> Unit = {},
    val quickSettings: () -> Unit = {},
    val network: () -> Unit = {},
    val volume: () -> Unit = {},
    val battery: () -> Unit = {},
    val calendar: () -> Unit = {},
    val dismissNotice: () -> Unit = {},
)

/** Which power actions the Start menu offers (each also works without the others). */
data class PowerOptions(val lock: Boolean = true, val sleep: Boolean = true, val restart: Boolean = false, val shutDown: Boolean = false)

/** Everything the Start menu shows. */
data class StartUiState(
    val apps: List<AppInfo> = emptyList(),
    val pinned: List<AppInfo> = emptyList(),
    val recent: List<AppInfo> = emptyList(),
    val taskbarPins: List<AppId> = emptyList(),
    val desktopIcons: List<AppId> = emptyList(),
    val userLabel: String = "",
    val power: PowerOptions = PowerOptions(),
)

data class StartActions(
    val launch: (AppId) -> Unit = {},
    val pinToStart: (AppId, Boolean) -> Unit = { _, _ -> },
    val pinToTaskbar: (AppId, Boolean) -> Unit = { _, _ -> },
    val addToDesktop: (AppId, Boolean) -> Unit = { _, _ -> },
    val appInfo: (String) -> Unit = {},
    val uninstall: (String) -> Unit = {},
    val settings: () -> Unit = {},
    val lock: () -> Unit = {},
    val sleep: () -> Unit = {},
    val restart: () -> Unit = {},
    val shutDown: () -> Unit = {},
    val close: () -> Unit = {},
)

/** Experience Desktop settings screen state. */
data class SettingsUiState(
    val settings: DesktopSettings = DesktopSettings(),
    val taskbarPins: List<AppInfo> = emptyList(),
    val limitations: List<Limitation> = emptyList(),
    val freeform: Boolean = false,
    val canWriteSecure: Boolean = false,
)

data class SettingsActions(
    val update: ((DesktopSettings) -> DesktopSettings) -> Unit = {},
    val unpin: (AppId) -> Unit = {},
    val movePin: (AppId, Int) -> Unit = { _, _ -> },
    val resetPins: () -> Unit = {},
    val restoreWallpaper: () -> Unit = {},
    val changeWallpaper: () -> Unit = {},
    val enableFreeform: () -> Unit = {},
    val notificationAccess: () -> Unit = {},
    val about: () -> Unit = {},
    val licences: () -> Unit = {},
    val back: () -> Unit = {},
)

/** About Experience Desktop OS. */
data class AboutUiState(
    val osVersion: String,
    val shellVersion: String,
    val base: String,
    val android: String,
    val kernel: String,
    val kernelSource: String,
)
