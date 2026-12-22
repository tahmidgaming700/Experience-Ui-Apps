package com.experience.desktopos

import android.app.Application
import android.content.Context
import android.os.Build
import android.provider.Settings
import com.experience.desktopos.model.AboutInfo
import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.AppInfo
import com.experience.desktopos.model.Capabilities
import com.experience.desktopos.model.ClockFormat
import com.experience.desktopos.model.DefaultApps
import com.experience.desktopos.model.Grants
import com.experience.desktopos.model.PinnedList
import com.experience.desktopos.model.TaskModel
import com.experience.desktopos.system.AppRepository
import com.experience.desktopos.system.DesktopStore
import com.experience.desktopos.system.GrantReader
import com.experience.desktopos.system.Hidden
import com.experience.desktopos.system.NotificationCounter
import com.experience.desktopos.system.PowerController
import com.experience.desktopos.system.StatusMonitor
import com.experience.desktopos.system.SystemSetup
import com.experience.desktopos.system.TaskRepository
import com.experience.desktopos.system.WindowLauncher
import com.experience.desktopos.ui.AboutUiState
import com.experience.desktopos.ui.DesktopUiState
import com.experience.desktopos.ui.PowerOptions
import com.experience.desktopos.ui.SettingsUiState
import com.experience.desktopos.ui.StartUiState
import com.experience.desktopos.ui.TrayState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.ZoneId

class DesktopApp : Application() {
    val services: DesktopServices by lazy { DesktopServices(this, MainScope()) }
}

val Context.desktop: DesktopServices get() = (applicationContext as DesktopApp).services

/**
 * The shell's process-wide services and the UI state built from them. The desktop activity starts
 * and stops the polling parts with its own lifecycle; the Start menu and settings reuse them.
 */
class DesktopServices(val context: Context, val scope: CoroutineScope) {
    val store = DesktopStore(context)
    val apps = AppRepository(context, scope)
    val tasks = TaskRepository(context, scope)
    val launcher = WindowLauncher(context, store, apps)
    val setup = SystemSetup(context, store, apps)
    val power = PowerController(context)
    val status = StatusMonitor(context)
    val notifications = NotificationCounter(context, scope)

    private val _grants = MutableStateFlow(GrantReader.read(context))
    val grants: StateFlow<Grants> = _grants
    private val noticeDismissed = MutableStateFlow(false)
    /** Other apps' HOME activities ("package/class") and the apps never force-stopped. */
    private data class PackageSets(val homeActivities: Set<String> = emptySet(), val protectedPackages: Set<String> = emptySet())
    private val packageSets = MutableStateFlow(PackageSets())
    private var taskOrder: List<Int> = emptyList()

    init {
        // First run: pin the default apps as soon as the app list has loaded.
        scope.launch {
            apps.apps.first { it.isNotEmpty() }
            setup.pinDefaults()
        }
        // Installed apps changed: their HOME activities and alarm holders may have too.
        scope.launch { apps.apps.collect { refreshPackageSets() } }
    }

    fun refreshGrants() {
        _grants.value = GrantReader.read(context)
        refreshPackageSets()
    }

    private fun refreshPackageSets() {
        scope.launch {
            packageSets.value = withContext(Dispatchers.IO) { PackageSets(apps.homeActivities(), apps.protectedPackages()) }
        }
    }

    fun dismissNotice() { noticeDismissed.value = true }

    fun start() {
        refreshGrants()
        tasks.start()
        status.start()
        notifications.start()
    }

    fun stop() {
        tasks.stop()
        status.stop()
        notifications.stop()
    }

    private fun resolve(ids: List<AppId>, all: List<AppInfo>): List<AppInfo> {
        val byId = all.associateBy { it.id }
        return ids.mapNotNull { byId[it] }
    }

    private val tray: StateFlow<TrayState> = combine(
        combine(status.now, status.system24h, store.settings) { now, sys24, s -> Triple(now, sys24, s) },
        status.battery, status.network, status.volume, notifications.count,
    ) { (now, sys24, s), battery, network, volume, count ->
        val zone = ZoneId.systemDefault()
        TrayState(
            time = ClockFormat.time(now, zone, s.clock24h ?: sys24),
            date = ClockFormat.date(now, zone),
            battery = battery, network = network, volume = volume, notificationCount = count,
        )
    }.stateIn(scope, SharingStarted.Eagerly, TrayState())

    val desktopState: StateFlow<DesktopUiState> = combine(
        combine(apps.apps, store.desktopIcons, store.taskbarPins) { a, d, p -> Triple(a, d, p) },
        tasks.tasks, tray, store.settings, combine(grants, noticeDismissed, packageSets) { g, n, p -> Triple(g, n, p) },
    ) { (all, desk, pins), raw, tray, settings, (grants, dismissed, sets) ->
        val windows = TaskModel.windows(raw, context.packageName, sets.homeActivities)
        val ordered = TaskModel.stableOrder(taskOrder, windows)
        taskOrder = ordered.map { it.taskId }
        val active = TaskModel.activeTaskId(raw, windows)
        val installed = all.map { it.id }.toSet()
        val items = TaskModel.taskbarItems(
            PinnedList.prune(pins, installed), ordered, active,
            labelOf = { id, pkg -> apps.labelOf(id, pkg) },
            appOf = { w -> apps.launcherFor(w.packageName) },
        ).map { it.copy(canForceStop = TaskModel.canForceStop(it.packageName, context.packageName, sets.protectedPackages)) }
        val limits = Capabilities.limitations(grants)
        DesktopUiState(
            settings = settings,
            desktopIcons = resolve(desk, all),
            taskbar = items,
            tray = tray,
            notice = if (dismissed || limits.isEmpty() || grants.systemApp && grants.realGetTasks) null
            else "Experience Desktop is running as a normal app, so some features are limited: " +
                limits.joinToString("; ") { it.feature } + ". See Experience Desktop settings.",
            canForceStop = Capabilities.canForceStop(grants),
            taskbarPins = pins,
        )
    }.stateIn(scope, SharingStarted.Eagerly, DesktopUiState())

    val startState: StateFlow<StartUiState> = combine(
        apps.apps, store.startPins, store.recent, combine(store.taskbarPins, store.desktopIcons) { t, d -> t to d }, grants,
    ) { all, pinned, recent, (taskbar, desk), g ->
        StartUiState(
            apps = all,
            pinned = resolve(pinned, all),
            recent = resolve(recent, all),
            taskbarPins = taskbar,
            desktopIcons = desk,
            userLabel = deviceName(),
            power = PowerOptions(lock = true, sleep = true, restart = Capabilities.canRestart(g), shutDown = Capabilities.canShutDown(g)),
        )
    }.stateIn(scope, SharingStarted.Eagerly, StartUiState())

    val settingsState: StateFlow<SettingsUiState> = combine(store.settings, store.taskbarPins, apps.apps, grants) { s, pins, all, g ->
        SettingsUiState(
            settings = s,
            taskbarPins = resolve(pins, all),
            limitations = Capabilities.limitations(g),
            freeform = g.freeform,
            canWriteSecure = g.writeSecureSettings,
        )
    }.stateIn(scope, SharingStarted.Eagerly, SettingsUiState())

    fun deviceName(): String =
        runCatching { Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME) }.getOrNull()?.takeIf { it.isNotBlank() }
            ?: Build.MODEL

    fun about(): AboutUiState {
        val shell = runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull() ?: "1.0"
        return AboutUiState(
            osVersion = AboutInfo.version(Hidden.prop("ro.experience.desktop.version"), shell),
            shellVersion = shell,
            base = AboutInfo.BASE,
            android = "${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
            kernel = System.getProperty("os.version").orEmpty(),
            kernelSource = AboutInfo.KERNEL_SOURCE,
        )
    }

    // --- pin editing -----------------------------------------------------------------------

    fun pinToTaskbar(id: AppId, pin: Boolean) =
        store.setTaskbarPins(if (pin) PinnedList.pin(store.taskbarPins.value, id) else PinnedList.unpin(store.taskbarPins.value, id))

    fun pinToStart(id: AppId, pin: Boolean) =
        store.setStartPins(if (pin) PinnedList.pin(store.startPins.value, id) else PinnedList.unpin(store.startPins.value, id))

    fun addToDesktop(id: AppId, add: Boolean) =
        store.setDesktopIcons(if (add) PinnedList.pin(store.desktopIcons.value, id) else PinnedList.unpin(store.desktopIcons.value, id))

    fun sortDesktop() {
        val byId = apps.apps.value.associateBy { it.id }
        store.setDesktopIcons(store.desktopIcons.value.sortedBy { byId[it]?.label?.lowercase() ?: it.packageName })
    }

    fun movePin(id: AppId, index: Int) = store.setTaskbarPins(PinnedList.move(store.taskbarPins.value, id, index))

    fun resetPins() {
        val all = apps.apps.value
        val browser = apps.browserPackage()
        store.setTaskbarPins(DefaultApps.taskbar(all, browser))
        store.setDesktopIcons(DefaultApps.desktop(all, browser))
        store.setStartPins(DefaultApps.start(all, browser))
    }

    /** Files app for "Open Files": the suite's, else DocumentsUI. */
    fun filesApp(): AppId? = DefaultApps.FILES.firstNotNullOfOrNull { apps.launcherFor(it) }
}
