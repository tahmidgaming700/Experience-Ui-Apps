package com.experience.updater.desktop

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Environment
import android.os.IBinder
import android.os.PowerManager
import android.os.StatFs
import android.util.Log
import com.experience.updater.MainActivity
import com.experience.updater.Prefs
import com.experience.updater.R
import com.experience.updater.download.DownloadService
import com.experience.updater.download.SaveTarget
import com.experience.updater.download.Storage
import com.experience.updater.download.VerificationException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.IOException

/** A verified image in Downloads: [path] as Android sees it (for the user's file manager). */
data class SavedImage(val id: String, val displayName: String, val path: String)

sealed interface DesktopDownloadState {
    val release: DesktopRelease?

    data object Idle : DesktopDownloadState { override val release: DesktopRelease? = null }
    data class Preparing(override val release: DesktopRelease) : DesktopDownloadState
    data class Running(override val release: DesktopRelease, val done: Long, val total: Long) : DesktopDownloadState
    data class Paused(override val release: DesktopRelease, val done: Long, val total: Long) : DesktopDownloadState
    data class Verifying(override val release: DesktopRelease, val done: Long, val total: Long) : DesktopDownloadState
    data class Verified(override val release: DesktopRelease, val saved: SavedImage) : DesktopDownloadState
    data class Failed(override val release: DesktopRelease, val message: String, val canResume: Boolean) : DesktopDownloadState
}

/**
 * Experience Desktop OS: the download of an installation image into the shared Downloads folder,
 * with pause and resume, checked against the release's SHA256SUMS. The file is only written, never
 * opened or installed by the app: the user writes it to a USB stick (DesktopGuide).
 *
 * One image is tracked at a time (Prefs.desktopDownload). Starting another version deletes the
 * previous one's partial file; a verified image of another version stays in Downloads (it is the
 * user's file then) and is only forgotten.
 */
object DesktopDownloads {
    private const val TAG = "ExperienceUpdater"
    const val MIME = "application/x-iso9660-image"

    /** Free space kept on top of the image, so the system never runs completely full. */
    private const val SPARE_BYTES = 512L shl 20

    private val _state = MutableStateFlow<DesktopDownloadState>(DesktopDownloadState.Idle)
    val state: StateFlow<DesktopDownloadState> = _state
    @Volatile internal var requested: DesktopRelease? = null
    @Volatile internal var deleteOnStop = false
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    /** Saved ids checked in this process (after a download or a restore). */
    private val checked = java.util.Collections.synchronizedSet(mutableSetOf<String>())

    internal fun set(s: DesktopDownloadState) {
        if (s is DesktopDownloadState.Verified) checked += s.saved.id
        _state.value = s
    }

    fun busy(): Boolean = _state.value.let { it is DesktopDownloadState.Preparing || it is DesktopDownloadState.Running || it is DesktopDownloadState.Verifying }

    fun start(context: Context, release: DesktopRelease) {
        if (busy()) return
        requested = release
        deleteOnStop = false
        _state.value = DesktopDownloadState.Preparing(release)
        try {
            context.startForegroundService(Intent(context, DesktopDownloadService::class.java))
        } catch (e: RuntimeException) {
            _state.value = DesktopDownloadState.Failed(release, "Couldn't start the download (${e.message ?: e.javaClass.simpleName}). Try again.", canResume = true)
        }
    }

    /** Stops the download and keeps what is downloaded, for a resume. */
    fun pause(context: Context) {
        deleteOnStop = false
        context.startService(Intent(context, DesktopDownloadService::class.java).setAction(DesktopDownloadService.ACTION_PAUSE))
    }

    /** Stops the download (if one runs) and deletes the partial file. */
    fun cancel(context: Context) {
        if (busy()) {
            deleteOnStop = true
            context.startService(Intent(context, DesktopDownloadService::class.java).setAction(DesktopDownloadService.ACTION_PAUSE))
        } else {
            discardPartial(context.applicationContext)
            _state.value = DesktopDownloadState.Idle
        }
    }

    /** Deletes a verified image from Downloads. */
    fun delete(context: Context, verified: DesktopDownloadState.Verified) {
        Storage.restoreInDownloads(context, verified.saved.id)?.delete()
        val prefs = Prefs(context)
        if (prefs.desktopDownload?.optString("id") == verified.saved.id) prefs.desktopDownload = null
        _state.value = DesktopDownloadState.Idle
    }

    fun dismiss() {
        val s = _state.value
        if (s is DesktopDownloadState.Failed) {
            _state.value = if (s.canResume) restoredPartial(s.release) ?: DesktopDownloadState.Idle else DesktopDownloadState.Idle
        }
    }

    internal fun discardPartial(context: Context) {
        val prefs = Prefs(context)
        val rec = prefs.desktopDownload ?: return
        if (rec.optBoolean("ready")) return
        Storage.restoreInDownloads(context, rec.optString("id"))?.delete()
        prefs.desktopDownload = null
    }

    private var appContext: Context? = null

    /** A partial download of [release] as Paused, with the bytes actually in the file; else null. */
    internal fun restoredPartial(release: DesktopRelease): DesktopDownloadState? {
        val ctx = appContext ?: return null
        val rec = Prefs(ctx).desktopDownload ?: return null
        if (!sameRelease(rec, release) || rec.optBoolean("ready")) return null
        val t = Storage.restoreInDownloads(ctx, rec.optString("id")) ?: return null
        val done = runCatching { t.length() }.getOrDefault(0L)
        return DesktopDownloadState.Paused(release, done, release.image.size)
    }

    private fun sameRelease(rec: JSONObject, release: DesktopRelease) =
        rec.optString("tag") == release.tag && rec.optLong("bytes") == release.image.size &&
            rec.optString("files") == release.image.files.joinToString(",") { it.name }

    /**
     * Shows what is already there for [release] after the app (re)started: a partial download as
     * Paused, a verified one as Verified once its file has been read back and checked again (in the
     * background, the first time in each process).
     */
    fun restore(context: Context, release: DesktopRelease) {
        val app = context.applicationContext
        appContext = app
        if (busy()) return
        val s = _state.value
        if ((s is DesktopDownloadState.Verified || s is DesktopDownloadState.Paused) && s.release?.tag == release.tag) return
        val prefs = Prefs(app)
        val rec = prefs.desktopDownload
        if (rec == null || !sameRelease(rec, release)) { _state.value = DesktopDownloadState.Idle; return }
        val target = Storage.restoreInDownloads(app, rec.optString("id"))
        if (target == null) { prefs.desktopDownload = null; _state.value = DesktopDownloadState.Idle; return }
        if (!rec.optBoolean("ready")) {
            _state.value = DesktopDownloadState.Paused(release, runCatching { target.length() }.getOrDefault(0L), release.image.size)
            return
        }
        val saved = SavedImage(rec.optString("id"), rec.optString("name"), rec.optString("path"))
        if (saved.id in checked) { _state.value = DesktopDownloadState.Verified(release, saved); return }
        requested = release
        _state.value = DesktopDownloadState.Verifying(release, 0, release.image.size)
        scope.launch {
            val r = runCatching {
                val expected = DesktopReleases.expected(release.image, DesktopModel.fetchSums(release))
                verify(target, release, expected) { DesktopDownloads.set(DesktopDownloadState.Verifying(release, it, release.image.size)) }
            }
            _state.value = when {
                r.isFailure -> DesktopDownloadState.Failed(
                    release, "The downloaded image could not be checked again (${r.exceptionOrNull()?.message ?: "error"}). Check for updates again to retry.", canResume = false,
                )
                r.getOrNull() == null -> { checked += saved.id; DesktopDownloadState.Verified(release, saved) }
                else -> {
                    runCatching { target.delete() }
                    prefs.desktopDownload = null
                    DesktopDownloadState.Failed(release, "${saved.displayName} no longer matches the release's SHA256SUMS, so it was deleted. Download it again.", canResume = false)
                }
            }
        }
    }

    /**
     * The PC is up to date, so a download record can only be for the running version or an older
     * one. The record is forgotten: a partial download is deleted (it can never be needed), and a
     * finished ISO stays in Downloads (it is the user's file; Files can delete it) without being read
     * back and checked again on each start. Returns the kept ISO's name, if there is one.
     */
    fun forgetOutdated(context: Context): String? {
        if (busy()) return null
        val app = context.applicationContext
        val prefs = Prefs(app)
        val rec = prefs.desktopDownload
        _state.value = DesktopDownloadState.Idle
        if (rec == null) return null
        val target = Storage.restoreInDownloads(app, rec.optString("id"))
        prefs.desktopDownload = null
        if (!rec.optBoolean("ready")) {
            runCatching { target?.delete() }
            return null
        }
        return if (target != null) rec.optString("name").ifBlank { null } else null
    }

    /** Null when [target] matches; else the name of the file that does not. */
    internal suspend fun verify(target: SaveTarget, release: DesktopRelease, expected: ExpectedHashes, progress: (Long) -> Unit): String? {
        val hashes = target.openRead().use { ImageFetch.hash(it, release.image.files.map { f -> f.size }, progress) }
        return ImageFetch.mismatch(release.image, expected, hashes)
    }

    /** The whole job, in [DesktopDownloadService]. */
    internal suspend fun run(context: Context, release: DesktopRelease) {
        appContext = context
        val prefs = Prefs(context)
        set(DesktopDownloadState.Preparing(release))
        // The checksums first: nothing is downloaded for an image that cannot be checked.
        val expected = DesktopReleases.expected(release.image, DesktopModel.fetchSums(release))
        if (!expected.covers(release.image)) {
            throw VerificationException("The release's SHA256SUMS has no checksum for ${release.image.isoName}, so the image can't be verified. Nothing was downloaded.")
        }
        var rec = prefs.desktopDownload
        var target: SaveTarget? = null
        if (rec != null) {
            val old = Storage.restoreInDownloads(context, rec.optString("id"))
            when {
                sameRelease(rec, release) && !rec.optBoolean("ready") -> target = old
                rec.optBoolean("ready") -> Unit // a verified image stays in Downloads
                else -> old?.let { runCatching { it.delete() } }
            }
            if (target == null) { prefs.desktopDownload = null; rec = null }
        }
        val total = release.image.size
        val have = runCatching { target?.length() ?: 0L }.getOrDefault(0L)
        val free = runCatching { StatFs(Environment.getExternalStorageDirectory().path).availableBytes }.getOrDefault(Long.MAX_VALUE)
        if (free < total - have + SPARE_BYTES) {
            throw IOException(
                "Not enough free space: the image needs ${DownloadService.formatSize(total - have)} more, and " +
                    "${DownloadService.formatSize(free)} is free. Free up some space and try again.",
            )
        }
        if (target == null) {
            target = Storage.createInDownloads(context, release.image.isoName, MIME)
            prefs.desktopDownload = JSONObject().put("tag", release.tag).put("bytes", total)
                .put("files", release.image.files.joinToString(",") { it.name }).put("id", target.id).put("ready", false)
        }
        ImageFetch.download(release.image, target) { done, all -> set(DesktopDownloadState.Running(release, done, all)) }
        set(DesktopDownloadState.Verifying(release, 0, total))
        val bad = verify(target, release, expected) { set(DesktopDownloadState.Verifying(release, it, total)) }
        if (bad != null) {
            target.delete()
            prefs.desktopDownload = null
            throw VerificationException("The download does not match the release's SHA256SUMS ($bad): it is damaged or was changed, so it was deleted. Try again.")
        }
        val s = target.finish()
        val saved = SavedImage(s.id, s.displayName, s.androidPath)
        prefs.desktopDownload = JSONObject().put("tag", release.tag).put("bytes", total)
            .put("files", release.image.files.joinToString(",") { it.name }).put("id", saved.id)
            .put("ready", true).put("name", saved.displayName).put("path", saved.path)
        Log.i(TAG, "desktop image verified: ${saved.path}")
        set(DesktopDownloadState.Verified(release, saved))
    }
}

/**
 * Foreground service (type dataSync) for one image download, with a progress notification and a
 * partial wake lock, like [DownloadService] for phone updates.
 */
class DesktopDownloadService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var job: Job? = null
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val release = DesktopDownloads.requested
        if (intent?.action == ACTION_PAUSE || release == null) {
            job?.cancel()
            if (job == null) stopSelf()
            return START_NOT_STICKY
        }
        if (job?.isActive == true) return START_NOT_STICKY
        DownloadService.createChannel(this)
        startForeground(NOTIFICATION_ID, progressNotification(release, 0, release.image.size), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        wakeLock = getSystemService(PowerManager::class.java)
            ?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ExperienceUpdater:desktop-download")
            ?.apply { setReferenceCounted(false); acquire(4 * 60 * 60 * 1000L) }
        job = scope.launch {
            var lastPercent = -1
            val watcher = launch {
                DesktopDownloads.state.collect { s ->
                    if (s is DesktopDownloadState.Running) {
                        val pct = if (s.total > 0) (s.done * 100 / s.total).toInt() else -1
                        if (pct != lastPercent) { lastPercent = pct; notify(progressNotification(release, s.done, s.total)) }
                    }
                }
            }
            val result: DesktopDownloadState = try {
                DesktopDownloads.run(applicationContext, release)
                DesktopDownloads.state.value
            } catch (e: CancellationException) {
                if (DesktopDownloads.deleteOnStop) {
                    DesktopDownloads.discardPartial(applicationContext)
                    DesktopDownloadState.Idle
                } else {
                    // Paused while preparing or verifying: the file's own length, not 0
                    val s = DesktopDownloads.state.value
                    (s as? DesktopDownloadState.Running)?.let { DesktopDownloadState.Paused(release, it.done, release.image.size) }
                        ?: DesktopDownloads.restoredPartial(release)
                        ?: DesktopDownloadState.Paused(release, 0L, release.image.size)
                }
            } catch (e: VerificationException) {
                DesktopDownloadState.Failed(release, e.message ?: "The download could not be verified.", canResume = false)
            } catch (e: IOException) {
                DesktopDownloadState.Failed(release, "Download stopped: ${e.message ?: e.javaClass.simpleName}. What is downloaded is kept; resume it later.", canResume = true)
            } catch (e: SecurityException) {
                DesktopDownloadState.Failed(release, "Downloads can't be written (${e.message}).", canResume = false)
            } catch (e: RuntimeException) {
                DesktopDownloadState.Failed(release, "Download stopped: ${e.message ?: e.javaClass.simpleName}.", canResume = true)
            }
            watcher.cancel()
            DesktopDownloads.set(result)
            finish(result)
        }
        return START_NOT_STICKY
    }

    private fun finish(result: DesktopDownloadState) {
        stopForeground(STOP_FOREGROUND_REMOVE)
        when (result) {
            is DesktopDownloadState.Verified -> notify(doneNotification("Download verified", "${result.saved.displayName} is in Downloads. Open Experience Updater for the upgrade steps."))
            is DesktopDownloadState.Failed -> notify(doneNotification("Download stopped", result.message))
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

    private fun notify(n: Notification) {
        if (DesktopModel.notificationsAllowed(this)) getSystemService(NotificationManager::class.java)?.notify(NOTIFICATION_ID, n)
    }

    private fun openApp(): PendingIntent = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    private fun progressNotification(release: DesktopRelease, done: Long, total: Long): Notification {
        val pause = PendingIntent.getService(this, 1, Intent(this, DesktopDownloadService::class.java).setAction(ACTION_PAUSE), PendingIntent.FLAG_IMMUTABLE)
        val pct = if (total > 0) (done * 100 / total).toInt() else 0
        return Notification.Builder(this, DownloadService.CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_update)
            .setContentTitle("Downloading ${DesktopOs.PRODUCT} ${release.version}")
            .setContentText(if (total > 0) "$pct% of ${DownloadService.formatSize(total)}" else DownloadService.formatSize(done))
            .setProgress(100, pct, total <= 0)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openApp())
            .addAction(Notification.Action.Builder(null, "Pause", pause).build())
            .build()
    }

    private fun doneNotification(title: String, text: String): Notification = Notification.Builder(this, DownloadService.CHANNEL_ID)
        .setSmallIcon(R.drawable.ic_stat_update)
        .setContentTitle(title)
        .setContentText(text)
        .setStyle(Notification.BigTextStyle().bigText(text))
        .setAutoCancel(true)
        .setContentIntent(openApp())
        .build()

    companion object {
        const val ACTION_PAUSE = "com.experience.updater.DESKTOP_PAUSE"
        private const val NOTIFICATION_ID = 3
    }
}
