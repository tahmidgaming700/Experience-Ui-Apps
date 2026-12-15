package com.experience.tvlauncher

import android.app.PendingIntent
import android.content.ActivityNotFoundException
import android.content.Intent
import android.media.tv.TvContract
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.util.Log
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.addCallback
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.experience.design.theme.ExperienceTheme
import com.experience.tvlauncher.model.HomeRow
import com.experience.tvlauncher.model.TvApp
import com.experience.tvlauncher.ui.HomeActions
import com.experience.tvlauncher.ui.HomeScreen

/** The Experience TV Home (HOME activity). */
class HomeActivity : ComponentActivity(), HomeActions {
    private val vm: HomeViewModel by viewModels()
    private val homeSignal = mutableIntStateOf(0)
    private val notificationAccess = mutableStateOf(false)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // BACK on the home screen does nothing (panels and menus close themselves).
        onBackPressedDispatcher.addCallback(this) { }
        setContent {
            val state by vm.state.collectAsStateWithLifecycle()
            val net by vm.net.collectAsStateWithLifecycle()
            val inputs by vm.inputs.collectAsStateWithLifecycle()
            val notifications by NotificationsService.active.collectAsStateWithLifecycle()
            ExperienceTheme(darkTheme = true) {
                HomeScreen(
                    state = state, net = net, inputs = inputs,
                    notifications = notifications, notificationAccess = notificationAccess.value,
                    homeSignal = homeSignal.intValue, actions = this,
                )
            }
        }
    }

    override fun onResume() {
        super.onResume()
        notificationAccess.value = NotificationsService.hasAccess(this)
        vm.refreshInputs()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // HOME while the home is already in front: back to the top.
        val home = intent.action == Intent.ACTION_MAIN && intent.hasCategory(Intent.CATEGORY_HOME)
        if (home && lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) homeSignal.intValue++
    }

    private fun start(intent: Intent, fallback: Intent? = null): Boolean {
        val i = Intent(intent).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return try {
            startActivity(i); true
        } catch (e: ActivityNotFoundException) {
            if (fallback != null) start(fallback) else {
                Log.w(TAG, "no activity for $intent")
                Toast.makeText(this, "Not available on this device", Toast.LENGTH_SHORT).show()
                false
            }
        } catch (e: SecurityException) {
            Log.w(TAG, "can't start $intent", e)
            false
        }
    }

    override fun launch(app: TvApp) { start(vm.launchIntent(app)) }

    override fun search() {
        start(Intent(Intent.ACTION_ASSIST), Intent(ACTION_GLOBAL_SEARCH))
    }

    override fun openSettings() { start(Intent(Settings.ACTION_SETTINGS)) }

    override fun openNetworkSettings() {
        start(Intent(Settings.ACTION_WIFI_SETTINGS), Intent(Settings.ACTION_SETTINGS))
    }

    override fun openInput(input: TvInputItem) {
        val uri: Uri = if (input.passthrough) TvContract.buildChannelUriForPassthroughInput(input.id) else TvContract.buildChannelsUriForInput(input.id)
        start(Intent(Intent.ACTION_VIEW, uri))
    }

    override fun openNotification(n: TvNotification) {
        try {
            n.contentIntent?.send()
        } catch (e: PendingIntent.CanceledException) {
            Log.w(TAG, "notification intent cancelled", e)
        }
    }

    override fun dismissNotification(n: TvNotification) = NotificationsService.dismiss(n.key)

    override fun enableNotifications() {
        if (!NotificationsService.enable(this)) {
            start(Intent(ACTION_NOTIFICATION_LISTENER_SETTINGS), Intent(Settings.ACTION_SETTINGS))
        }
        notificationAccess.value = NotificationsService.hasAccess(this)
    }

    override fun appInfo(app: TvApp) {
        start(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", app.packageName, null)))
    }

    override fun uninstall(app: TvApp) {
        start(Intent(Intent.ACTION_DELETE, Uri.fromParts("package", app.packageName, null)))
    }

    override fun toggleFavourite(key: String) = vm.toggleFavourite(key)
    override fun hide(key: String) = vm.hide(key)
    override fun unhide(key: String) = vm.unhide(key)
    override fun move(row: HomeRow, shown: List<String>, key: String, delta: Int) = vm.move(row, shown, key, delta)
    override fun setRowOrder(row: HomeRow, keys: List<String>) = vm.setRowOrder(row, keys)
    override fun setRowHidden(row: HomeRow, hidden: Boolean) = vm.setRowHidden(row, hidden)
    override fun resetOrder() = vm.resetOrder()

    private companion object {
        const val TAG = "ExperienceTvHome"
        /** SearchManager.INTENT_ACTION_GLOBAL_SEARCH. */
        const val ACTION_GLOBAL_SEARCH = "android.search.action.GLOBAL_SEARCH"
        const val ACTION_NOTIFICATION_LISTENER_SETTINGS = "android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS"
    }
}
