package com.experience.desktopos.ui

import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.lifecycle.lifecycleScope
import com.experience.desktopos.desktop
import com.experience.desktopos.system.SystemPanels
import com.experience.design.theme.ExperienceTheme
import kotlinx.coroutines.launch

/** Experience Desktop settings, About Experience Desktop OS and the open-source licences. */
class SettingsActivity : ComponentActivity() {
    private enum class Page { MAIN, ABOUT, LICENCES }

    private val services get() = desktop

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContent {
            val state by services.settingsState.collectAsState()
            var page by rememberSaveable { mutableStateOf(Page.MAIN) }
            ExperienceTheme(seedOverride = state.settings.accentSeed) {
                BackHandler(enabled = page != Page.MAIN) { page = if (page == Page.LICENCES) Page.ABOUT else Page.MAIN }
                when (page) {
                    Page.MAIN -> SettingsScreen(state, actions(onAbout = { page = Page.ABOUT }, onLicences = { page = Page.LICENCES }))
                    Page.ABOUT -> AboutScreen(services.about(), onLicences = { page = Page.LICENCES }, onBack = { page = Page.MAIN })
                    Page.LICENCES -> LicencesScreen(onBack = { page = Page.ABOUT })
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        services.refreshGrants()
    }

    private fun toast(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()

    private fun actions(onAbout: () -> Unit, onLicences: () -> Unit) = SettingsActions(
        update = { t ->
            services.store.updateSettings(t)
            lifecycleScope.launch {
                services.setup.run(null, services.grants.value) // applies the Meta key and accent choices
                services.refreshGrants()
            }
        },
        unpin = { services.pinToTaskbar(it, false) },
        movePin = { id, i -> services.movePin(id, i) },
        resetPins = { services.resetPins(); toast("Pinned apps reset.") },
        restoreWallpaper = {
            lifecycleScope.launch { toast(if (services.setup.setExperienceWallpaper()) "Experience wallpaper restored." else "The wallpaper could not be set.") }
        },
        changeWallpaper = {
            runCatching { startActivity(Intent.createChooser(SystemPanels.setWallpaper, "Change wallpaper")) }
                .onFailure { toast("No wallpaper app is installed.") }
        },
        enableFreeform = {
            val ok = runCatching {
                Settings.Global.putString(contentResolver, "enable_freeform_support", "1") &&
                    Settings.Global.putString(contentResolver, "force_resizable_activities", "1") &&
                    Settings.Global.putString(contentResolver, "enable_non_resizable_multi_window", "1")
            }.getOrDefault(false)
            services.refreshGrants()
            toast(if (ok) "Freeform windows are on." else "Freeform windows could not be turned on.")
        },
        notificationAccess = {
            runCatching { startActivity(services.notifications.accessSettingsIntent()) }
                .recoverCatching { startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) }
                .onFailure { toast("Notification access settings are not available.") }
        },
        about = onAbout,
        licences = onLicences,
        back = { finish() },
    )
}
