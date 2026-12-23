package com.experience.updater.desktop

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.util.Log
import com.experience.updater.MainActivity
import com.experience.updater.Prefs
import com.experience.updater.R
import com.experience.updater.download.DownloadService
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.IOException
import java.net.HttpURLConnection
import java.net.SocketTimeoutException
import java.net.URL
import java.net.UnknownHostException
import java.text.DateFormat
import java.util.Date

sealed interface DesktopCheckState {
    data object Idle : DesktopCheckState
    data object Checking : DesktopCheckState
    data class Done(val result: DesktopCheckResult, val checkedAt: Long) : DesktopCheckState
}

/** One installed Experience app (informational): [version] is null when it is not installed. */
data class InstalledApp(val packageName: String, val name: String, val version: String?)

/**
 * Experience Desktop OS mode: checking GitHub releases for a newer Desktop OS, and the daily
 * automatic check (DesktopCheckJob). Never runs anything as root and never changes the system.
 */
object DesktopModel {
    private const val TAG = "ExperienceUpdater"
    const val USER_AGENT = "ExperienceUpdater (Experience Desktop OS)"
    const val UPDATES_CHANNEL = "desktop_updates"
    private const val UPDATE_NOTIFICATION_ID = 2

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var checkJob: Job? = null
    private val _check = MutableStateFlow<DesktopCheckState>(DesktopCheckState.Idle)
    val check: StateFlow<DesktopCheckState> = _check

    fun check(context: Context, system: DesktopSystem) {
        val app = context.applicationContext
        checkJob?.cancel()
        _check.value = DesktopCheckState.Checking
        checkJob = scope.launch {
            var result = runCheck(app, system)
            Log.i(TAG, "desktop check: $result")
            if (result is DesktopCheckResult.Available) DesktopDownloads.restore(app, result.latest)
            // Up to date: an earlier download is for this version or an older one. It is not read
            // back and checked again on every start; a finished ISO stays in Downloads, named once.
            if (result is DesktopCheckResult.UpToDate) result = result.copy(keptImage = DesktopDownloads.forgetOutdated(app))
            _check.value = DesktopCheckState.Done(result, System.currentTimeMillis())
        }
    }

    /** One check (blocking, for the app's coroutine and for the daily job). */
    fun runCheck(context: Context, system: DesktopSystem): DesktopCheckResult = try {
        if (!online(context)) {
            DesktopCheckResult.Error("This PC is offline. Connect to the internet and check again.")
        } else {
            DesktopReleases.evaluate(system.version, DesktopReleases.parse(fetchReleases()))
        }
    } catch (e: CancellationException) {
        throw e
    } catch (e: UnknownHostException) {
        DesktopCheckResult.Error("GitHub can't be reached (no internet connection, or the name could not be looked up).")
    } catch (e: SocketTimeoutException) {
        DesktopCheckResult.Error("GitHub did not answer in time. Check again later.")
    } catch (e: IOException) {
        DesktopCheckResult.Error(e.message ?: "Couldn't reach GitHub (${e.javaClass.simpleName}).")
    } catch (e: RuntimeException) {
        DesktopCheckResult.Error("The check failed (${e.message ?: e.javaClass.simpleName}).")
    }

    private fun online(context: Context): Boolean {
        val cm = context.getSystemService(ConnectivityManager::class.java) ?: return true
        val caps = runCatching { cm.getNetworkCapabilities(cm.activeNetwork) }.getOrNull() ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private fun fetchReleases(): String {
        val conn = (URL(DesktopReleases.API_URL).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000; readTimeout = 20_000
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("X-GitHub-Api-Version", "2022-11-28")
            setRequestProperty("User-Agent", USER_AGENT)
            setRequestProperty("Cache-Control", "no-cache")
        }
        try {
            val code = conn.responseCode
            if (code !in 200..299) {
                throw IOException(
                    DesktopReleases.httpError(code, conn.getHeaderField("X-RateLimit-Remaining"), conn.getHeaderField("X-RateLimit-Reset"), System.currentTimeMillis()) {
                        DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(it))
                    },
                )
            }
            return conn.inputStream.bufferedReader().use { it.readText() }
        } finally {
            conn.disconnect()
        }
    }

    /** The release's SHA256SUMS, parsed. */
    fun fetchSums(release: DesktopRelease): Map<String, String> {
        val conn = (URL(release.sums.url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000; readTimeout = 20_000
            instanceFollowRedirects = true
            setRequestProperty("User-Agent", USER_AGENT)
        }
        try {
            val code = conn.responseCode
            if (code !in 200..299) throw IOException("SHA256SUMS of ${release.tag} could not be downloaded (HTTP $code)")
            // a checksum list is a few kilobytes; refuse anything absurd
            val text = conn.inputStream.use { input ->
                val out = java.io.ByteArrayOutputStream()
                val buf = ByteArray(16 * 1024)
                while (out.size() < (1 shl 20)) {
                    val n = input.read(buf)
                    if (n < 0) break
                    out.write(buf, 0, n)
                }
                String(out.toByteArray(), Charsets.UTF_8)
            }
            return DesktopReleases.parseSums(text)
        } finally {
            conn.disconnect()
        }
    }

    /** Package versions of the Experience apps of Experience Desktop OS (informational). */
    fun installedApps(context: Context): List<InstalledApp> = DesktopGuide.APPS.map { (pkg, name) ->
        val version = try {
            context.packageManager.getPackageInfo(pkg, 0).versionName ?: "installed"
        } catch (e: PackageManager.NameNotFoundException) {
            null
        }
        InstalledApp(pkg, name, version)
    }

    fun notificationsAllowed(context: Context): Boolean = Build.VERSION.SDK_INT < 33 ||
        context.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    fun createChannel(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        if (nm.getNotificationChannel(UPDATES_CHANNEL) == null) {
            nm.createNotificationChannel(
                NotificationChannel(UPDATES_CHANNEL, context.getString(R.string.channel_desktop_updates), NotificationManager.IMPORTANCE_DEFAULT),
            )
        }
        DownloadService.createChannel(context)
    }

    /**
     * After an automatic check: a notification for a newer Desktop OS, once per version. Returns
     * true when one was posted.
     */
    fun notifyIfNew(context: Context, result: DesktopCheckResult): Boolean {
        val r = result as? DesktopCheckResult.Available ?: return false
        if (r.current == null) return false // the running version is unknown: no claim that this is newer
        val prefs = Prefs(context)
        val v = r.latest.version.toString()
        if (prefs.desktopNotified == v || !notificationsAllowed(context)) return false
        createChannel(context)
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val text = "${DesktopOs.PRODUCT} $v is available (you have ${r.current}). Open Experience Updater to download it."
        val n = Notification.Builder(context, UPDATES_CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_update)
            .setContentTitle("${DesktopOs.PRODUCT} $v")
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        context.getSystemService(NotificationManager::class.java)?.notify(UPDATE_NOTIFICATION_ID, n)
        prefs.desktopNotified = v
        return true
    }
}
