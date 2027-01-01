package com.experience.updater.download

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import com.experience.updater.MainActivity
import com.experience.updater.R
import com.experience.updater.logic.OsBuild
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.IOException
import java.util.Collections

sealed interface DownloadState {
    data object Idle : DownloadState
    data class Running(val build: OsBuild, val done: Long, val total: Long, val connections: Int = 1) : DownloadState
    data class Verifying(val build: OsBuild) : DownloadState
    data class Ready(val build: OsBuild, val saved: Saved) : DownloadState
    data class Failed(val build: OsBuild, val message: String, val noSdCard: Boolean = false) : DownloadState
}

/** App-wide download state, shared by [DownloadService] and the UI. */
object DownloadController {
    private val _state = MutableStateFlow<DownloadState>(DownloadState.Idle)
    val state: StateFlow<DownloadState> = _state
    @Volatile internal var requested: OsBuild? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    /** Saved ids whose file on the card was hashed in this process (after download or restore). */
    private val checked: MutableSet<String> = Collections.synchronizedSet(mutableSetOf())

    internal fun set(s: DownloadState) {
        if (s is DownloadState.Ready) checked += s.saved.id
        _state.value = s
    }

    /** True while a download (or its check) runs, of any build. */
    fun busy(): Boolean = _state.value.let { it is DownloadState.Running || it is DownloadState.Verifying }

    /** Starts (or resumes) the download of [build] in the foreground service. */
    fun start(context: Context, build: OsBuild) {
        if (_state.value is DownloadState.Running || _state.value is DownloadState.Verifying) return
        requested = build
        _state.value = DownloadState.Running(build, 0, build.size)
        try {
            context.startForegroundService(Intent(context, DownloadService::class.java))
        } catch (e: RuntimeException) { // e.g. a background-start restriction
            _state.value = DownloadState.Failed(build, "Couldn't start the download (${e.message ?: e.javaClass.simpleName}). Try again.")
        }
    }

    fun cancel(context: Context) {
        context.startService(Intent(context, DownloadService::class.java).setAction(DownloadService.ACTION_CANCEL))
    }

    /**
     * Shows an already verified download of [build] (after the app was restarted). Its file is
     * read back from the card and hashed again (in the background, shown as Verifying) the first
     * time in each process: the card may have been changed or damaged in between.
     */
    fun restore(context: Context, build: OsBuild) {
        val s = _state.value
        if (s is DownloadState.Running || s is DownloadState.Verifying) return
        if (s is DownloadState.Ready && s.build.sha256 == build.sha256) return
        val saved = Downloader.existing(context, build)
        if (saved == null) { _state.value = DownloadState.Idle; return }
        if (saved.id in checked) { _state.value = DownloadState.Ready(build, saved); return }
        _state.value = DownloadState.Verifying(build)
        val app = context.applicationContext
        scope.launch {
            val sha = try { Downloader.sha256(app, saved) } catch (e: Exception) { null }
            _state.value = when (sha) {
                build.sha256 -> { checked += saved.id; DownloadState.Ready(build, saved) }
                null -> DownloadState.Failed(build, "The download on the microSD card can't be read right now (was the card removed?). Check again with the card inserted.")
                else -> {
                    runCatching { Downloader.delete(app, saved) }
                    DownloadState.Failed(build, "The download on the microSD card no longer matches its SHA-256, so it was deleted. Download it again.")
                }
            }
        }
    }

    fun delete(context: Context, ready: DownloadState.Ready) {
        Downloader.delete(context, ready.saved)
        _state.value = DownloadState.Idle
    }

    fun dismiss() { if (_state.value is DownloadState.Failed) _state.value = DownloadState.Idle }
}

/**
 * Foreground service (type dataSync) that runs one download with a progress notification, so a
 * 1+ GB download survives leaving the app and the screen turning off (with a partial wake lock).
 * If the notification permission (Android 13) is refused, the download still runs; only the
 * notification is hidden.
 */
class DownloadService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var job: Job? = null
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val build = DownloadController.requested
        if (intent?.action == ACTION_CANCEL || build == null) {
            job?.cancel()
            if (job == null) stopSelf()
            return START_NOT_STICKY
        }
        if (job?.isActive == true) return START_NOT_STICKY
        createChannel(this)
        val n = progressNotification(build, 0, build.size)
        startForeground(NOTIFICATION_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        wakeLock = getSystemService(PowerManager::class.java)
            ?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ExperienceUpdater:download")
            ?.apply { setReferenceCounted(false); acquire(3 * 60 * 60 * 1000L) }
        job = scope.launch {
            var lastPercent = -1
            val result: DownloadState = try {
                val saved = Downloader.download(
                    applicationContext, build,
                    progress = { done, total, connections ->
                        DownloadController.set(DownloadState.Running(build, done, total, connections))
                        val pct = if (total > 0) (done * 100 / total).toInt() else -1
                        if (pct != lastPercent) { lastPercent = pct; notify(progressNotification(build, done, total)) }
                    },
                    verifying = { DownloadController.set(DownloadState.Verifying(build)) },
                )
                DownloadState.Ready(build, saved)
            } catch (e: CancellationException) {
                DownloadState.Idle
            } catch (e: NoSdCardException) {
                DownloadState.Failed(build, NoSdCardException.NO_SD_CARD, noSdCard = true)
            } catch (e: IOException) {
                DownloadState.Failed(build, "Download stopped: ${e.message ?: e.javaClass.simpleName}. Tap Download to resume.")
            } catch (e: SecurityException) {
                DownloadState.Failed(build, "The microSD card can't be written (${e.message}).")
            } catch (e: RuntimeException) {
                // MediaStore / the storage stack can throw across binder (card removed, volume gone).
                DownloadState.Failed(build, "Download stopped: ${e.message ?: e.javaClass.simpleName}. Tap Download to resume.")
            }
            DownloadController.set(result)
            finish(result)
        }
        return START_NOT_STICKY
    }

    private fun finish(result: DownloadState) {
        stopForeground(STOP_FOREGROUND_REMOVE)
        when (result) {
            is DownloadState.Ready -> notify(doneNotification("Download verified", "${result.saved.displayName} is on the microSD card. Open the updater for the install steps."))
            is DownloadState.Failed -> notify(doneNotification("Download stopped", result.message))
            else -> Unit
        }
        wakeLock?.let { if (it.isHeld) it.release() }
        stopSelf()
    }

    override fun onDestroy() {
        scope.cancel()
        wakeLock?.let { if (it.isHeld) it.release() }
        super.onDestroy()
    }

    private fun canNotify(): Boolean = Build.VERSION.SDK_INT < 33 ||
        checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun notify(n: Notification) {
        if (canNotify()) getSystemService(NotificationManager::class.java)?.notify(NOTIFICATION_ID, n)
    }

    private fun openApp(): PendingIntent = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    private fun progressNotification(build: OsBuild, done: Long, total: Long): Notification {
        val cancel = PendingIntent.getService(
            this, 1, Intent(this, DownloadService::class.java).setAction(ACTION_CANCEL), PendingIntent.FLAG_IMMUTABLE,
        )
        val pct = if (total > 0) (done * 100 / total).toInt() else 0
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_update)
            .setContentTitle("Downloading ${build.label}")
            .setContentText(if (total > 0) "$pct% of ${formatSize(total)}" else formatSize(done))
            .setProgress(100, pct, total <= 0)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openApp())
            .addAction(Notification.Action.Builder(null, "Pause", cancel).build())
            .build()
    }

    private fun doneNotification(title: String, text: String): Notification = Notification.Builder(this, CHANNEL_ID)
        .setSmallIcon(R.drawable.ic_stat_update)
        .setContentTitle(title)
        .setContentText(text)
        .setStyle(Notification.BigTextStyle().bigText(text))
        .setAutoCancel(true)
        .setContentIntent(openApp())
        .build()

    companion object {
        const val ACTION_CANCEL = "com.experience.updater.CANCEL"
        const val CHANNEL_ID = "downloads"
        private const val NOTIFICATION_ID = 1

        /**
         * Creating the channel early (when the app opens) is what makes Android 13+ ask an app
         * with targetSdk 30 for the notification permission.
         */
        fun createChannel(context: Context) {
            val nm = context.getSystemService(NotificationManager::class.java) ?: return
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                nm.createNotificationChannel(
                    NotificationChannel(CHANNEL_ID, context.getString(R.string.channel_downloads), NotificationManager.IMPORTANCE_LOW),
                )
            }
        }

        fun formatSize(bytes: Long): String = when {
            bytes >= 1L shl 30 -> "%.2f GB".format(bytes / (1L shl 30).toDouble())
            bytes >= 1L shl 20 -> "%.1f MB".format(bytes / (1L shl 20).toDouble())
            else -> "$bytes bytes"
        }
    }
}
