package com.experience.desktopos.ui

import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.lifecycleScope
import com.experience.design.theme.ExperienceTheme
import com.experience.desktopos.desktop
import com.experience.desktopos.model.TaskModel
import com.experience.desktopos.model.TaskbarClick
import com.experience.desktopos.system.SystemPanels
import kotlinx.coroutines.launch

/**
 * The HOME activity: the desktop with its icons and taskbar. Home presses (onNewIntent with
 * CATEGORY_HOME) toggle Start; Ctrl+Esc and the Search key open it, and typing on the desktop
 * starts a search.
 */
class DesktopActivity : ComponentActivity() {
    private val services get() = desktop
    private val menuHost = MenuHost { at, items, title -> FlyoutActivity.showMenu(this, at, items, title) }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        // The home screen has nothing to go back to.
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) { override fun handleOnBackPressed() = Unit })
        setContent {
            val settings by services.store.settings.collectAsState()
            val state by services.desktopState.collectAsState()
            ExperienceTheme(seedOverride = settings.accentSeed) {
                // Context menus open in the flyout task, above app windows (see MenuHost).
                CompositionLocalProvider(LocalMenuHost provides menuHost) {
                    DesktopScreen(state, services.apps, actions())
                }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        services.start()
        lifecycleScope.launch {
            val done = services.setup.run(this@DesktopActivity, services.grants.value)
            if (done.isNotEmpty()) services.refreshGrants()
        }
    }

    override fun onStop() {
        services.stop()
        super.onStop()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.action == Intent.ACTION_MAIN && intent.hasCategory(Intent.CATEGORY_HOME)) {
            FlyoutActivity.toggle(this, FlyoutActivity.Panel.START)
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        when {
            keyCode == KeyEvent.KEYCODE_ESCAPE && event.isCtrlPressed -> { FlyoutActivity.toggle(this, FlyoutActivity.Panel.START); return true }
            keyCode == KeyEvent.KEYCODE_SEARCH -> { FlyoutActivity.toggle(this, FlyoutActivity.Panel.START); return true }
            !event.isCtrlPressed && !event.isAltPressed && !event.isMetaPressed && event.repeatCount == 0 -> {
                val c = event.unicodeChar
                if (c != 0 && Character.isLetterOrDigit(c)) {
                    FlyoutActivity.toggle(this, FlyoutActivity.Panel.START, query = String(Character.toChars(c)))
                    return true
                }
            }
        }
        return super.onKeyDown(keyCode, event)
    }

    private fun toast(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()

    private fun open(intent: Intent, failure: String) {
        if (!services.launcher.open(this, intent)) toast(failure)
    }

    private fun actions() = DesktopActions(
        openApp = { id -> if (!services.launcher.launch(this, id)) toast("This app cannot be opened.") },
        taskbarClick = { item ->
            when (val c = TaskModel.click(item)) {
                is TaskbarClick.Launch -> if (!services.launcher.launch(this, c.app)) toast("${item.label} cannot be opened.")
                is TaskbarClick.Focus -> if (!services.tasks.focus(c.taskId)) item.app?.let { services.launcher.launch(this, it) }
                TaskbarClick.Nothing -> Unit
            }
        },
        toggleStart = { FlyoutActivity.toggle(this, FlyoutActivity.Panel.START) },
        openSearch = { FlyoutActivity.toggle(this, FlyoutActivity.Panel.START) },
        pinToTaskbar = { id, pin -> services.pinToTaskbar(id, pin) },
        removeFromDesktop = { id -> services.addToDesktop(id, false) },
        sortDesktop = { services.sortDesktop() },
        appInfo = { pkg -> open(SystemPanels.appInfo(pkg), "App info is not available.") },
        forceStop = { pkg -> if (!services.tasks.forceStop(pkg)) toast("Force stop needs Experience Desktop OS (FORCE_STOP_PACKAGES).") },
        changeWallpaper = {
            // A new task: started from the home task it would otherwise stay full screen behind the windows.
            runCatching { startActivity(Intent.createChooser(SystemPanels.setWallpaper, "Change wallpaper").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                .onFailure { toast("No wallpaper app is installed.") }
        },
        restoreWallpaper = {
            lifecycleScope.launch {
                toast(if (services.setup.setExperienceWallpaper()) "Experience wallpaper restored." else "The wallpaper could not be set.")
            }
        },
        displaySettings = { open(SystemPanels.displaySettings, "Display settings are not available.") },
        personalize = { open(Intent(this, SettingsActivity::class.java), "Experience Desktop settings cannot be opened.") },
        systemSettings = { open(SystemPanels.systemSettings, "Settings are not available.") },
        openFiles = {
            val files = services.filesApp()
            if (files == null || !services.launcher.launch(this, files)) toast("No files app is installed.")
        },
        notifications = {
            if (!SystemPanels.notifications(this)) {
                if (services.notifications.count.value == null) open(services.notifications.accessSettingsIntent(), "Notifications are not available.")
                else toast("The notification panel cannot be opened from here.")
            }
        },
        quickSettings = { if (!SystemPanels.quickSettings(this)) open(SystemPanels.systemSettings, "Quick settings are not available.") },
        network = { if (!services.launcher.open(this, SystemPanels.wifiPanel)) open(SystemPanels.wifiSettings, "Network settings are not available.") },
        volume = { FlyoutActivity.toggle(this, FlyoutActivity.Panel.VOLUME) },
        battery = { open(SystemPanels.batterySettings, "Battery settings are not available.") },
        calendar = { FlyoutActivity.toggle(this, FlyoutActivity.Panel.CALENDAR) },
        dismissNotice = { services.dismissNotice() },
    )
}
