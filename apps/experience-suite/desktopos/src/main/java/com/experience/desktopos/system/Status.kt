package com.experience.desktopos.system

import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.database.ContentObserver
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.wifi.WifiManager
import android.os.BatteryManager
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.app.Notification
import android.text.format.DateFormat
import android.util.Log
import androidx.core.content.ContextCompat
import com.experience.desktopos.model.BatteryStatus
import com.experience.desktopos.model.NetworkKind
import com.experience.desktopos.model.NetworkStatus
import com.experience.desktopos.model.NotificationCount
import com.experience.desktopos.model.NotificationInfo
import com.experience.desktopos.model.VolumeStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * System tray data: clock tick, battery, network, volume. Started and stopped with the desktop.
 * Each source is optional: a failure leaves its default (hidden / offline) value.
 */
class StatusMonitor(private val context: Context) {
    private val main = Handler(Looper.getMainLooper())

    private val _now = MutableStateFlow(System.currentTimeMillis())
    val now: StateFlow<Long> = _now.asStateFlow()
    private val _system24h = MutableStateFlow(is24h())
    val system24h: StateFlow<Boolean> = _system24h.asStateFlow()
    private val _battery = MutableStateFlow(BatteryStatus(present = false, percent = 0, charging = false))
    val battery: StateFlow<BatteryStatus> = _battery.asStateFlow()
    private val _network = MutableStateFlow(NetworkStatus())
    val network: StateFlow<NetworkStatus> = _network.asStateFlow()
    private val _volume = MutableStateFlow(VolumeStatus())
    val volume: StateFlow<VolumeStatus> = _volume.asStateFlow()

    private val audio = context.getSystemService(AudioManager::class.java)
    private val connectivity = context.getSystemService(ConnectivityManager::class.java)
    private val wifi = context.applicationContext.getSystemService(WifiManager::class.java)
    private var started = 0

    private fun is24h() = runCatching { DateFormat.is24HourFormat(context) }.getOrDefault(true)

    private val timeReceiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            _now.value = System.currentTimeMillis()
            _system24h.value = is24h()
        }
    }

    private val batteryReceiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) = updateBattery(i)
    }

    private val volumeReceiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) = updateVolume()
    }

    private val settingsObserver = object : ContentObserver(main) {
        override fun onChange(selfChange: Boolean) {
            updateVolume()
            _system24h.value = is24h()
        }
    }

    private val netCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) = updateNetwork(caps)
        override fun onLost(network: Network) { _network.value = NetworkStatus() }
    }

    fun start() {
        if (started++ > 0) return
        _now.value = System.currentTimeMillis()
        _system24h.value = is24h()
        runCatching {
            ContextCompat.registerReceiver(context, timeReceiver, IntentFilter().apply {
                addAction(Intent.ACTION_TIME_TICK); addAction(Intent.ACTION_TIME_CHANGED); addAction(Intent.ACTION_TIMEZONE_CHANGED)
            }, ContextCompat.RECEIVER_NOT_EXPORTED)
        }
        runCatching {
            ContextCompat.registerReceiver(context, batteryReceiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED), ContextCompat.RECEIVER_NOT_EXPORTED)
                ?.let { updateBattery(it) }
        }
        runCatching {
            ContextCompat.registerReceiver(context, volumeReceiver, IntentFilter(VOLUME_CHANGED_ACTION), ContextCompat.RECEIVER_NOT_EXPORTED)
        }
        runCatching {
            context.contentResolver.registerContentObserver(Settings.System.CONTENT_URI, true, settingsObserver)
        }
        runCatching { connectivity?.registerDefaultNetworkCallback(netCallback, main) }
        runCatching { connectivity?.activeNetwork?.let { n -> connectivity.getNetworkCapabilities(n)?.let { updateNetwork(it) } } }
        updateVolume()
    }

    fun stop() {
        if (started == 0 || --started > 0) return
        runCatching { context.unregisterReceiver(timeReceiver) }
        runCatching { context.unregisterReceiver(batteryReceiver) }
        runCatching { context.unregisterReceiver(volumeReceiver) }
        runCatching { context.contentResolver.unregisterContentObserver(settingsObserver) }
        runCatching { connectivity?.unregisterNetworkCallback(netCallback) }
    }

    private fun updateBattery(i: Intent) {
        _battery.value = BatteryStatus.from(
            present = i.getBooleanExtra(BatteryManager.EXTRA_PRESENT, false),
            level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1),
            scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, -1),
            plugged = i.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0),
        )
    }

    private fun updateNetwork(caps: NetworkCapabilities) {
        val validated = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        _network.value = when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> {
                @Suppress("DEPRECATION")
                val rssi = runCatching { wifi?.connectionInfo?.rssi ?: -100 }.getOrDefault(-100)
                val level = runCatching { wifi?.calculateSignalLevel(rssi) ?: 0 }.getOrDefault(0)
                val max = runCatching { wifi?.maxSignalLevel ?: 4 }.getOrDefault(4).coerceAtLeast(1)
                NetworkStatus(NetworkKind.WIFI, (level * 4 / max).coerceIn(0, 4), validated)
            }
            caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> NetworkStatus(NetworkKind.ETHERNET, 0, validated)
            else -> NetworkStatus(NetworkKind.OTHER, 0, validated)
        }
    }

    private fun updateVolume() {
        val a = audio ?: return
        runCatching {
            _volume.value = VolumeStatus(
                level = a.getStreamVolume(AudioManager.STREAM_MUSIC),
                max = a.getStreamMaxVolume(AudioManager.STREAM_MUSIC),
                muted = a.isStreamMute(AudioManager.STREAM_MUSIC),
            )
        }
    }

    fun setVolume(level: Int) {
        runCatching {
            audio?.setStreamVolume(AudioManager.STREAM_MUSIC, level, 0)
            updateVolume()
        }.onFailure { Log.w("ExperienceDesktop", "volume: $it") }
    }

    fun toggleMute() {
        runCatching {
            audio?.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_TOGGLE_MUTE, 0)
            updateVolume()
        }
    }

    private companion object {
        /** AudioManager.VOLUME_CHANGED_ACTION (hidden constant). */
        const val VOLUME_CHANGED_ACTION = "android.media.VOLUME_CHANGED_ACTION"
    }
}

/**
 * Notification count for the tray, from the best available source:
 *  1. [NotificationCountService] when the user granted notification access (live updates);
 *  2. the privileged INotificationManager list (ACCESS_NOTIFICATIONS), polled every few seconds;
 *  3. none: the count is null and the tray offers to open the notification-access settings.
 *
 * Android 13 keeps notification-listener approvals in NotificationManagerService's own policy file
 * (ManagedServices); writing Settings.Secure enabled_notification_listeners at run time does not
 * grant access (NotificationManagerService reads it only to migrate a policy file that has no
 * managed-services section, and when restoring a backup), and the grant API needs
 * MANAGE_NOTIFICATION_LISTENERS (signature|installer). So the shell never writes that setting. (An
 * image could pre-grant listener access on a fresh /data with config_defaultListenerAccessPackages,
 * which NotificationManagerService applies when it has no policy file yet; Experience Desktop OS
 * 1.0 does not.)
 */
class NotificationCounter(private val context: Context, private val scope: CoroutineScope) {
    private val _count = MutableStateFlow<Int?>(null)
    val count: StateFlow<Int?> = _count.asStateFlow()
    private var job: Job? = null
    private var users = 0

    fun start() {
        users++
        if (job?.isActive == true) return
        job = scope.launch {
            launch {
                combine(NotificationCountService.listening, NotificationCountService.count) { live, n -> if (live) n else null }
                    .collect { n -> if (n != null) _count.value = n }
            }
            while (isActive) {
                if (!NotificationCountService.listening.value) _count.value = withContext(Dispatchers.Default) { privilegedCount() }
                delay(POLL_MS)
            }
        }
    }

    fun stop() {
        users = (users - 1).coerceAtLeast(0)
        if (users == 0) { job?.cancel(); job = null }
    }

    private fun privilegedCount(): Int? {
        if (context.checkSelfPermission("android.permission.ACCESS_NOTIFICATIONS") != android.content.pm.PackageManager.PERMISSION_GRANTED) return null
        val list = Hidden.activeNotifications(context) ?: return null
        return NotificationCount.count(list.map { it.toInfo() })
    }

    /** The system page where the user allows notification access for the shell. */
    fun accessSettingsIntent(): Intent =
        Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS)
            .putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME, ComponentName(context, NotificationCountService::class.java).flattenToString())

    private companion object { const val POLL_MS = 4000L }
}

internal fun StatusBarNotification.toInfo() = NotificationInfo(
    packageName = packageName,
    isGroupSummary = notification.flags and Notification.FLAG_GROUP_SUMMARY != 0,
    isOngoing = isOngoing,
    isClearable = isClearable,
)

/** Notification listener used once the user grants notification access. Counts only. */
class NotificationCountService : NotificationListenerService() {
    override fun onListenerConnected() {
        listening.value = true
        update()
    }

    override fun onListenerDisconnected() {
        listening.value = false
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) = update()
    override fun onNotificationRemoved(sbn: StatusBarNotification?) = update()

    private fun update() {
        val list = runCatching { activeNotifications?.toList().orEmpty() }.getOrDefault(emptyList())
        count.value = NotificationCount.count(list.map { it.toInfo() })
    }

    companion object {
        val listening = MutableStateFlow(false)
        val count = MutableStateFlow(0)
    }
}

/** System panels and pages opened from the tray and the desktop menu. */
object SystemPanels {
    fun notifications(context: Context): Boolean = Hidden.expandNotificationsPanel(context)
    fun quickSettings(context: Context): Boolean = Hidden.expandSettingsPanel(context)

    val wifiPanel = Intent(Settings.Panel.ACTION_INTERNET_CONNECTIVITY)
    val volumePanel = Intent(Settings.Panel.ACTION_VOLUME)
    val wifiSettings = Intent(Settings.ACTION_WIFI_SETTINGS)
    val displaySettings = Intent(Settings.ACTION_DISPLAY_SETTINGS)
    val batterySettings = Intent(Intent.ACTION_POWER_USAGE_SUMMARY)
    val dateSettings = Intent(Settings.ACTION_DATE_SETTINGS)
    val soundSettings = Intent(Settings.ACTION_SOUND_SETTINGS)
    val systemSettings = Intent(Settings.ACTION_SETTINGS)
    val setWallpaper = Intent(Intent.ACTION_SET_WALLPAPER)

    fun appInfo(packageName: String) = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.fromParts("package", packageName, null))
    fun uninstall(packageName: String) = Intent(Intent.ACTION_DELETE, android.net.Uri.fromParts("package", packageName, null))
}
