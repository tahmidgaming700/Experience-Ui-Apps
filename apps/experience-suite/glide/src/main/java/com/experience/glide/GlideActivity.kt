package com.experience.glide

import android.app.Activity
import android.app.ActivityManager
import android.app.AlertDialog
import android.app.role.RoleManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.os.BatteryManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.FrameMetrics
import android.view.Window
import android.view.WindowInsets
import android.widget.Toast
import com.experience.glide.data.AppRepository
import com.experience.glide.data.PhoneCheck
import com.experience.glide.model.AppEntry
import com.experience.glide.model.Favourites
import com.experience.glide.motion.FrameStats
import com.experience.glide.ui.AppsView
import com.experience.glide.ui.ControlsView
import com.experience.glide.ui.HomeView
import com.experience.glide.ui.ShellView
import com.experience.glide.ui.dpi
import kotlin.concurrent.thread

/** The home screen. Draws nothing while nothing moves: no timers, no idle animation. */
class GlideActivity : Activity() {
    private lateinit var repository: AppRepository
    private lateinit var home: HomeView
    private lateinit var appsView: AppsView
    private lateinit var controls: ControlsView
    internal lateinit var shell: ShellView
        private set

    private var apps: List<AppEntry> = emptyList()
    private var favourites = Favourites()
    private var searchWhenOpen = false

    private val main = Handler(Looper.getMainLooper())
    private val stats = FrameStats()
    private val frameListener = Window.OnFrameMetricsAvailableListener { _, metrics, _ ->
        if (repository.meter && metrics.getMetric(FrameMetrics.FIRST_DRAW_FRAME) == 0L) {
            stats.add(metrics.getMetric(FrameMetrics.TOTAL_DURATION), frameBudget(metrics))
        }
    }

    private val cameras by lazy { getSystemService(CameraManager::class.java) }
    private var torchCamera: String? = null
    private var torchOn = false
    private val torchCallback = object : CameraManager.TorchCallback() {
        override fun onTorchModeChanged(cameraId: String, enabled: Boolean) {
            if (cameraId == torchCamera) {
                torchOn = enabled
                controls.setChecked(R.string.torch, enabled)
            }
        }
    }

    private val ticker = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            home.updateClock()
            updateFacts()
        }
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.setDecorFitsSystemWindows(false)
        val iconSize = dpi(52f)
        repository = AppRepository(this, iconSize)
        home = HomeView(this, iconSize).apply {
            leftHand = repository.leftHand
            onOpen = ::open
            onMenu = ::showMenu
            onAllApps = { shell.goTo(1) }
            onSearch = { searchWhenOpen = true; shell.goTo(1) }
            onControls = { shell.goTo(-1) }
        }
        appsView = AppsView(this, iconSize).apply {
            onOpen = ::open
            onMenu = ::showMenu
        }
        controls = ControlsView(this)
        shell = ShellView(this, home, appsView, controls).apply {
            onSettled = ::settled
            setOnApplyWindowInsetsListener { _, insets ->
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                for (panel in listOf(home, appsView, controls)) panel.setPadding(0, bars.top, 0, bars.bottom)
                insets
            }
        }
        buildControls()
        setContentView(shell)

        repository.onApps = ::showApps
        repository.onIcon = { id, bitmap ->
            home.setIcon(id, bitmap)
            appsView.setIcon(id, bitmap)
        }
        repository.start()
    }

    private fun buildControls() {
        controls.build(
            rows = listOf(
                listOf(
                    ControlsView.Tile(R.string.torch, false, ::toggleTorch),
                    ControlsView.Tile(R.string.wifi) { openSettings(Settings.Panel.ACTION_INTERNET_CONNECTIVITY) },
                    ControlsView.Tile(R.string.bluetooth) { openSettings(Settings.ACTION_BLUETOOTH_SETTINGS) },
                ),
                listOf(
                    ControlsView.Tile(R.string.display) { openSettings(Settings.ACTION_DISPLAY_SETTINGS) },
                    ControlsView.Tile(R.string.battery_settings) { openSettings(Intent.ACTION_POWER_USAGE_SUMMARY) },
                    ControlsView.Tile(R.string.settings) { openSettings(Settings.ACTION_SETTINGS) },
                ),
            ),
            footer = listOf(
                ControlsView.Tile(R.string.left_hand, repository.leftHand) {
                    repository.leftHand = !repository.leftHand
                    home.leftHand = repository.leftHand
                    controls.setChecked(R.string.left_hand, repository.leftHand)
                },
                ControlsView.Tile(R.string.meter, repository.meter) {
                    repository.meter = !repository.meter
                    stats.reset()
                    controls.setChecked(R.string.meter, repository.meter)
                    showMeter()
                },
                ControlsView.Tile(R.string.set_home, action = ::askForHome),
                ControlsView.Tile(R.string.phone_check, action = ::showPhoneCheck),
            ),
        )
        torchCamera = runCatching {
            cameras.cameraIdList.firstOrNull { cameras.getCameraCharacteristics(it).get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true }
        }.getOrNull()
        if (torchCamera == null) controls.hide(R.string.torch)
        showMeter()
    }

    override fun onStart() {
        super.onStart()
        registerReceiver(ticker, IntentFilter().apply {
            addAction(Intent.ACTION_TIME_TICK)
            addAction(Intent.ACTION_TIME_CHANGED)
            addAction(Intent.ACTION_TIMEZONE_CHANGED)
        })
        if (torchCamera != null) cameras.registerTorchCallback(torchCallback, main)
        window.addOnFrameMetricsAvailableListener(frameListener, main)
        home.updateClock()
        updateFacts()
        updateHomeTile()
        controls.refresh()
        repository.loadIcons(favourites.ids + apps.map { it.id })
    }

    override fun onStop() {
        super.onStop()
        unregisterReceiver(ticker)
        if (torchCamera != null) cameras.unregisterTorchCallback(torchCallback)
        window.removeOnFrameMetricsAvailableListener(frameListener)
        // Come back to a settled home screen, whatever was open.
        shell.goTo(0, animate = false)
    }

    override fun onDestroy() {
        repository.stop()
        super.onDestroy()
    }

    /** The home button while Glide is already in front. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (shell.target != 0) shell.goTo(0)
    }

    @Deprecated("The replacement needs API 33")
    override fun onBackPressed() {
        // Home is the last screen: Back never closes it when it is the home app.
        if (shell.target != 0) shell.goTo(0) else if (!isHomeApp()) moveTaskToBack(true)
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level >= TRIM_MEMORY_BACKGROUND) {
            repository.trimIcons(favourites.ids)
            appsView.setApps(apps, repository::cachedIcon)
        }
    }

    private fun showApps(found: List<AppEntry>) {
        apps = found
        favourites = repository.favourites(found)
        appsView.setApps(found, repository::cachedIcon)
        showFavourites()
        repository.loadIcons(favourites.ids + found.map { it.id })
    }

    private fun showFavourites() {
        val byId = apps.associateBy { it.id }
        // An app on removable storage can be missing for a while, so its place is kept.
        home.setFavourites(favourites.ids.mapNotNull(byId::get), repository::cachedIcon)
    }

    private fun open(id: String) {
        appsView.hideKeyboard()
        if (!repository.launch(id)) toast(R.string.cannot_open)
    }

    private fun showMenu(id: String) {
        val app = apps.firstOrNull { it.id == id } ?: return
        val pinned = id in favourites
        val items = listOf(
            (if (pinned) R.string.menu_remove else R.string.menu_add) to {
                if (!pinned && favourites.full) {
                    toast(R.string.dial_full)
                } else {
                    favourites = if (pinned) favourites.remove(id) else favourites.add(id)
                    repository.saveFavourites(favourites)
                    showFavourites()
                }
            },
            R.string.menu_info to { repository.showInfo(id) },
            R.string.menu_uninstall to { repository.uninstall(id) },
        )
        AlertDialog.Builder(this)
            .setTitle(app.label)
            .setItems(items.map { getString(it.first) }.toTypedArray()) { _, i -> items[i].second() }
            .show()
    }

    private fun settled(panel: Int) {
        if (panel == 1 && searchWhenOpen) appsView.openSearch()
        if (panel != 1) appsView.reset()
        if (panel == -1) {
            controls.refresh()
            showMeter()
        }
        searchWhenOpen = false
    }

    private fun frameBudget(metrics: FrameMetrics): Long {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) return metrics.getMetric(FrameMetrics.DEADLINE)
        return (1e9f / (display?.refreshRate ?: 60f)).toLong()
    }

    /** Nothing is drawn while Glide stands still, so every counted frame belongs to a motion. */
    private fun showMeter() {
        controls.setMeterText(
            when {
                !repository.meter -> null
                stats.frames == 0 -> getString(R.string.meter_idle)
                else -> getString(R.string.meter_result, stats.frames, stats.late, stats.slowestMs)
            },
        )
    }

    private fun updateFacts() {
        val memory = ActivityManager.MemoryInfo().also { getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        val ram = getString(R.string.memory_free, PhoneCheck.gigabytes(memory.availMem), PhoneCheck.gigabytes(memory.totalMem))
        val battery = getSystemService(BatteryManager::class.java).getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        home.setFacts(if (battery in 0..100) "${getString(R.string.battery, battery)}  ·  $ram" else ram)
    }

    private fun isHomeApp() = getSystemService(RoleManager::class.java).isRoleHeld(RoleManager.ROLE_HOME)

    private fun updateHomeTile() {
        if (isHomeApp()) controls.hide(R.string.set_home)
    }

    private fun askForHome() {
        val roles = getSystemService(RoleManager::class.java)
        if (roles.isRoleAvailable(RoleManager.ROLE_HOME)) startActivityForResult(roles.createRequestRoleIntent(RoleManager.ROLE_HOME), 1)
        else openSettings(Settings.ACTION_HOME_SETTINGS)
    }

    private fun toggleTorch() {
        val camera = torchCamera ?: return
        runCatching { cameras.setTorchMode(camera, !torchOn) }.onFailure { toast(R.string.cannot_open) }
    }

    private fun openSettings(action: String) {
        runCatching { startActivity(Intent(action)) }.onFailure { toast(R.string.cannot_open) }
    }

    private fun showPhoneCheck() {
        val dialog = AlertDialog.Builder(this)
            .setTitle(R.string.phone_check)
            .setMessage(R.string.checking)
            .setNegativeButton(R.string.close, null)
            .setPositiveButton(R.string.share, null)
            .show()
        val share = dialog.getButton(AlertDialog.BUTTON_POSITIVE).apply { isEnabled = false }
        thread(name = "phone-check") {
            val report = PhoneCheck.report(applicationContext)
            main.post {
                if (!dialog.isShowing) return@post
                dialog.setMessage(report)
                share.isEnabled = true
                share.setOnClickListener {
                    val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, report)
                    startActivity(Intent.createChooser(send, null))
                }
            }
        }
    }

    private fun toast(text: Int) = Toast.makeText(this, text, Toast.LENGTH_SHORT).show()
}
