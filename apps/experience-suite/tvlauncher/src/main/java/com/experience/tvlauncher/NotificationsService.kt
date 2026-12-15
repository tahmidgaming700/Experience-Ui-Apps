package com.experience.tvlauncher

import android.app.Notification
import android.app.PendingIntent
import android.content.ComponentName
import android.content.Context
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.lang.ref.WeakReference

/** A notification as the TV home's side panel shows it. */
data class TvNotification(
    val key: String,
    val packageName: String,
    val appLabel: String,
    val title: String,
    val text: String,
    val postedAt: Long,
    val clearable: Boolean,
    val contentIntent: PendingIntent?,
)

/**
 * Notification listener that feeds the home screen's notification panel. Android TV has
 * no notification shade on this base, so the home shows active notifications itself.
 */
class NotificationsService : NotificationListenerService() {

    override fun onListenerConnected() {
        instance = WeakReference(this)
        publish()
    }

    override fun onListenerDisconnected() {
        if (instance?.get() === this) instance = null
        _active.value = emptyList()
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) = publish()
    override fun onNotificationRemoved(sbn: StatusBarNotification?) = publish()

    override fun onDestroy() {
        if (instance?.get() === this) instance = null
        super.onDestroy()
    }

    private fun publish() {
        val list = runCatching { activeNotifications?.toList().orEmpty() }.getOrDefault(emptyList())
        _active.value = list
            .filter { sbn ->
                val n = sbn.notification
                // Ongoing media/system chrome and group summaries are not useful as cards.
                (n.flags and Notification.FLAG_GROUP_SUMMARY) == 0 && n.extras != null
            }
            .map { it.toTv(this) }
            .filter { it.title.isNotBlank() || it.text.isNotBlank() }
            .sortedByDescending { it.postedAt }
    }

    companion object {
        private val _active = MutableStateFlow<List<TvNotification>>(emptyList())
        /** Active notifications while the listener is connected (empty otherwise). */
        val active: StateFlow<List<TvNotification>> = _active.asStateFlow()

        @Volatile private var instance: WeakReference<NotificationsService>? = null

        fun component(context: Context) = ComponentName(context, NotificationsService::class.java)

        fun hasAccess(context: Context): Boolean =
            context.packageName in NotificationManagerCompat.getEnabledListenerPackages(context)

        /**
         * Turns notification access on for this app by appending its listener to
         * enabled_notification_listeners (needs WRITE_SECURE_SETTINGS, granted to the
         * priv-app). Existing listeners are kept. Returns false when not permitted.
         */
        fun enable(context: Context): Boolean = runCatching {
            val resolver = context.contentResolver
            val me = component(context).flattenToString()
            val current = Settings.Secure.getString(resolver, ENABLED_LISTENERS).orEmpty()
            val entries = current.split(':').filter { it.isNotBlank() }
            if (me !in entries) Settings.Secure.putString(resolver, ENABLED_LISTENERS, (entries + me).joinToString(":"))
            requestRebind(component(context))
            true
        }.getOrDefault(false)

        /** Dismisses a clearable notification. */
        fun dismiss(key: String) {
            runCatching { instance?.get()?.cancelNotification(key) }
        }

        /** Settings.Secure.ENABLED_NOTIFICATION_LISTENERS (a hidden constant). */
        private const val ENABLED_LISTENERS = "enabled_notification_listeners"

        private fun StatusBarNotification.toTv(context: Context): TvNotification {
            val n = notification
            val extras = n.extras
            val appLabel = runCatching {
                val pm = context.packageManager
                pm.getApplicationLabel(pm.getApplicationInfo(packageName, 0)).toString()
            }.getOrDefault(packageName)
            return TvNotification(
                key = key,
                packageName = packageName,
                appLabel = appLabel,
                title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty(),
                text = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT) ?: extras.getCharSequence(Notification.EXTRA_TEXT))?.toString().orEmpty(),
                postedAt = postTime,
                clearable = isClearable,
                contentIntent = n.contentIntent,
            )
        }
    }
}
