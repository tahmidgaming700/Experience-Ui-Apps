package com.experience.tvlauncher.data

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.ApplicationInfo
import android.content.pm.LauncherApps
import android.graphics.drawable.Drawable
import android.os.Handler
import android.os.Looper
import android.os.UserHandle
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.core.graphics.drawable.toBitmap
import com.experience.tvlauncher.model.TvApp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Pictures of an app: its 16:9 banner (activity, else application) and its icon. */
data class AppVisual(val banner: ImageBitmap?, val icon: ImageBitmap?)

/**
 * Lists the launchable apps of the current user: activities in LEANBACK_LAUNCHER (TV
 * apps) and, for apps without one, LAUNCHER (phone apps). Kept current through
 * [LauncherApps.Callback] (install, remove, update, enable/disable).
 */
class AppsRepository(private val context: Context, private val scope: CoroutineScope) {
    private val pm = context.packageManager
    private val launcherApps = context.getSystemService(LauncherApps::class.java)

    private val _apps = MutableStateFlow<List<TvApp>>(emptyList())
    val apps: StateFlow<List<TvApp>> = _apps.asStateFlow()
    private val _visuals = MutableStateFlow<Map<String, AppVisual>>(emptyMap())
    val visuals: StateFlow<Map<String, AppVisual>> = _visuals.asStateFlow()

    private val reloads = Channel<Unit>(Channel.CONFLATED)
    private val callback = object : LauncherApps.Callback() {
        override fun onPackageRemoved(packageName: String, user: UserHandle) = reload()
        override fun onPackageAdded(packageName: String, user: UserHandle) = reload()
        override fun onPackageChanged(packageName: String, user: UserHandle) = reload()
        override fun onPackagesAvailable(packageNames: Array<out String>, user: UserHandle, replacing: Boolean) = reload()
        override fun onPackagesUnavailable(packageNames: Array<out String>, user: UserHandle, replacing: Boolean) = reload()
    }

    fun start() {
        runCatching { launcherApps?.registerCallback(callback, Handler(Looper.getMainLooper())) }
        scope.launch {
            reloads.trySend(Unit)
            for (u in reloads) {
                load()
                delay(250) // coalesce bursts (an update sends removed + added + changed)
            }
        }
    }

    fun stop() {
        runCatching { launcherApps?.unregisterCallback(callback) }
    }

    fun reload() { reloads.trySend(Unit) }

    private suspend fun load() = withContext(Dispatchers.IO) {
        val leanback = query(Intent.CATEGORY_LEANBACK_LAUNCHER)
        val leanbackPackages = leanback.map { it.packageName }.toSet()
        val phone = query(Intent.CATEGORY_LAUNCHER).filter { it.packageName !in leanbackPackages }
        val apps = (leanback.map { it to true } + phone.map { it to false })
            .distinctBy { it.first.packageName to it.first.name }
            .map { (info, isLeanback) ->
                TvApp(
                    key = ComponentName(info.packageName, info.name).flattenToShortString(),
                    packageName = info.packageName,
                    label = info.loadLabel(pm).toString().ifBlank { info.packageName },
                    leanback = isLeanback,
                    system = (info.applicationInfo.flags and (ApplicationInfo.FLAG_SYSTEM or ApplicationInfo.FLAG_UPDATED_SYSTEM_APP)) != 0,
                )
            }
        val infos = (leanback + phone).associateBy { ComponentName(it.packageName, it.name).flattenToShortString() }
        val visuals = apps.associate { app ->
            val info = infos.getValue(app.key)
            val banner = if (app.leanback) runCatching { info.loadBanner(pm) }.getOrNull()?.render(BANNER_W, BANNER_H) else null
            val icon = runCatching { info.loadIcon(pm) }.getOrNull()?.render(ICON, ICON)
            app.key to AppVisual(banner, icon)
        }
        _visuals.value = visuals
        _apps.value = apps
    }

    private fun query(category: String): List<ActivityInfo> {
        val intent = Intent(Intent.ACTION_MAIN).addCategory(category)
        return runCatching { pm.queryIntentActivities(intent, 0).map { it.activityInfo } }.getOrDefault(emptyList())
            .filter { it.enabled && it.applicationInfo.enabled && it.exported }
    }

    private fun Drawable.render(w: Int, h: Int): ImageBitmap? = runCatching {
        val iw = intrinsicWidth.takeIf { it > 0 } ?: w
        val ih = intrinsicHeight.takeIf { it > 0 } ?: h
        // Keep the drawable's aspect ratio, bounded by (w, h).
        val scale = minOf(w.toFloat() / iw, h.toFloat() / ih)
        toBitmap((iw * scale).toInt().coerceAtLeast(1), (ih * scale).toInt().coerceAtLeast(1)).asImageBitmap()
    }.getOrNull()

    /** Intent that launches [app] in a new task. */
    fun launchIntent(app: TvApp): Intent =
        Intent(Intent.ACTION_MAIN)
            .addCategory(if (app.leanback) Intent.CATEGORY_LEANBACK_LAUNCHER else Intent.CATEGORY_LAUNCHER)
            .setComponent(ComponentName.unflattenFromString(app.key))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)

    private companion object {
        const val BANNER_W = 400
        const val BANNER_H = 225
        const val ICON = 144
    }
}
